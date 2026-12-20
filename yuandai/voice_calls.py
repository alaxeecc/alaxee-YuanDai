"""同一时间一通电话。先作废旧通话，再等它释放；协商返回时再核对归属。"""
from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException

from . import checkup, diagnostics as diag, voice as vc
from .tasks import STOPPED


@dataclass(eq=False)
class Call:
    ticket: str | None
    handler: Any
    brain: Any = None
    observer: Any = None
    negotiating: bool = False
    closed: bool = False
    releasing: bool = False

    def guard(self, fn):
        def live(*args, **kwargs):
            if not self.closed:
                return fn(*args, **kwargs)
        return live


class VoiceCalls:
    """领号来自同步 GET；接线、换线和挂断由同一事件循环处理。"""
    TTL = 180
    LIMIT = 32

    def __init__(self):
        self.pending = {}
        self.lock = threading.Lock()
        self.current: Call | None = None

    def issue(self):
        with self.lock:
            now = time.monotonic()
            while self.pending:
                first = next(iter(self.pending))
                if len(self.pending) < self.LIMIT and self.pending[first] > now:
                    break
                self.pending.pop(first)
            ticket = secrets.token_urlsafe(24)
            self.pending[ticket] = now + self.TTL
            return ticket

    def _take(self, ticket):
        # 接听或放弃后，更早的未接拨号也失效；不用网页时钟，刷新或换页不重置顺序。
        with self.lock:
            if self.pending.get(ticket, 0) <= time.monotonic():
                return False
            while ticket in self.pending:
                self.pending.pop(next(iter(self.pending)))
            return True

    def active(self):
        # 占线从接受拨号开始，含等待旧连接释放和新连接协商；此时不应再被唤醒。
        # PATCH/重协商则必须先拿到 answer 的 pc_id，不能只凭占线状态放行。
        return self.current is not None

    def peer(self, ticket, pc_id):
        call = self.current
        if not call or call.ticket != ticket or not call.brain or not pc_id or pc_id not in call.handler._pcs_map:
            checkup.mark(None, 'voice_call', 'skipped', '忽略不属于当前通话的连接请求')
            raise HTTPException(404, '没有这条语音连接')
        return call

    def claim(self, ticket, pc_id, *, restart_pc=False):
        if pc_id is not None:
            call = self.peer(ticket, pc_id)
            if call.negotiating:
                raise HTTPException(409, '这条语音连接正在协商。')
            # Pipecat 硬重建会先发 disconnected、换 pc_id，直接拆掉现有管道。
            # 在碰连接前拒绝；同一 pc_id 的普通重协商不受影响。
            if restart_pc:
                checkup.mark(None, 'voice_call', 'skipped', '保留当前通话，未重建连接')
                raise HTTPException(409, '不能在通话中重建连接，请先挂断再拨打。')
            return call
        if ticket is None:
            if not self.current or self.current.ticket is None:
                checkup.mark(None, 'voice_call', 'skipped', '旧版网页没有编号，无法区分两次旧版拨号')
                return None
        elif self._take(ticket):
            return None
        self._expired()

    @staticmethod
    def _expired():
        checkup.mark(None, 'voice_call', 'skipped', '忽略已失效的拨号')
        raise HTTPException(409, '这次拨号已失效，请重新拨打。')

    async def hangup(self, ticket):
        if ticket is not None and self._take(ticket):  # 挂断先于 offer 到达
            return False
        call = self.current
        if call is None and ticket is None:
            return True  # 兼容不经 WebRTC 的旧入口，仍返回手上的事是否在做
        if not call or ticket != call.ticket:
            checkup.mark(None, 'voice_call', 'skipped', '忽略不属于当前通话的挂断')
            return False
        await self.close(call)
        return True

    async def close(self, call):
        if call is self.current:
            self.current = None
        if not call.closed:
            call.closed = True
            if call.brain:
                try:
                    call.brain.stop()  # 先把手上的事交回聊天，不能等旧管道的 finally
                except Exception:
                    checkup.fell_back('voice_call', '通话结束时交接任务失败')
            if call.observer:
                try:
                    call.observer({'type': 'call_ended'})
                except Exception:
                    checkup.fell_back('voice_call', '通话结束通知失败')
        # pipecat 在回调后才登记连接（重协商也会重新登记）。未返回时由 offer 收尾。
        if call.negotiating or call.releasing:
            return
        call.releasing = True
        try:
            await call.handler.close()
        except BaseException as exc:
            call.releasing = False  # 管道 finally 可以重试
            checkup.fell_back('voice_call', '释放通话连接失败')
            if not isinstance(exc, Exception):
                raise

    async def offer(self, ticket, existing, factory, request, start):
        if existing is None:
            call = Call(ticket, factory())
            previous, self.current = self.current, call
        else:
            previous, call = None, existing
        connection = None

        async def ready(pc):
            # 回调抛错也挡不住 pipecat 登记。等 answer 通过检查才启动管道。
            nonlocal connection
            connection = pc

        try:
            if previous:
                await self.close(previous)
            if call.closed:
                self._expired()
            call.negotiating = True
            try:
                answer = await call.handler.handle_web_request(request, ready)
            finally:
                call.negotiating = False
            if call.closed:
                self._expired()
            sdp = answer.get('sdp') if isinstance(answer, dict) else None
            if not sdp or not vc.sdp_candidates(sdp):
                diag.report('语音通话', '远黛这边一个网络地址也没有，声音通道连不上',
                            vc.ice_summary(sdp or '', request.sdp) + '\n' + vc.runtime_versions())
                raise HTTPException(503, '语音通道开不了：' + vc.no_address_reason())
            pc_id = answer.get('pc_id')
            if existing is not None:
                if connection is not None or pc_id != request.pc_id or pc_id not in call.handler._pcs_map:
                    raise HTTPException(503, '语音连接已断开，请重新拨打。')
            else:
                if not pc_id or connection is None or call.handler._pcs_map.get(pc_id) is not connection:
                    raise HTTPException(503, '语音连接没有建立，请重新拨打。')
                start(call, connection)
                if ticket:
                    checkup.mark(None, 'voice_call', 'used')
            return answer
        except BaseException as exc:
            # 取消、旧协商迟到、无地址都只清这一通。get_answer 抛错时可能还没入表。
            if not call.closed:
                checkup.mark(None, 'voice_call', 'failed', '语音协商未完成')
            try:
                if connection is not None and connection not in call.handler._pcs_map.values():
                    await connection.disconnect()
            except Exception:
                checkup.fell_back('voice_call', '释放未登记的连接失败')
            finally:
                await self.close(call)
            if isinstance(exc, Exception) and not isinstance(exc, HTTPException):
                raise HTTPException(503, '语音连接没有建立，请重新拨打。') from None
            raise

    async def serve(self, call, run_call, connection, resolved, **kw):
        if call.closed:
            return

        def observe(event):
            if call.closed or not call.observer or event.get('type') == 'call_ended':
                return
            try:
                call.observer(event)
            except Exception:
                checkup.fell_back('voice_call', '通话状态通知失败')

        try:
            await run_call(connection, resolved, call.brain, observer=observe, **kw)
        finally:
            await self.close(call)


class VoiceHandoff:
    """待续任务只放一处；前台归属、插话和明确停止都由 st.lock 仲裁。"""

    def __init__(self, st, start_worker, finish_turn):
        self.st, self.start_worker, self.finish_turn = st, start_worker, finish_turn
        self.talk = dict(owned=False, away=False, interjected=False, cancelled=False, task="")
        self.waiters = set()
        self.queued = None  # 只给线程发领取凭证，不提前交走任务
        self.chat_id = None

    def _clear_pending_locked(self):
        self.talk.update(interjected=False, task="")
        self.queued = self.chat_id = None
        self.waiters.clear()

    def manual_claim_locked(self):
        """任务页的线程确已开始，或启动前已明确停止；只撤销同一任务的自动接手。"""
        if self.talk["task"] and self.talk["task"] == self.st.resuming_task_id:
            self._clear_pending_locked()

    def cancel_locked(self):
        """明确停止优先于插话，包括已停在检查点、接手线程还没启动的空档。"""
        if self.st.busy and not self.talk["owned"]:
            self.manual_claim_locked()  # 无关的文字轮或其他任务不影响待续语音
            return
        self.talk["cancelled"] = True
        self._clear_pending_locked()

    def interrupt_locked(self):
        if self.talk["owned"] and not self.talk["cancelled"]:
            self.talk["interjected"] = True
            self.st.stop_event.set()

    def claim(self, retired, busy_error):
        """新一句先登记，避免上一轮刚释放，续做线程就抢在这句话之前。"""
        st, talk = self.st, self.talk
        waiter = object()
        with st.lock:
            if retired():
                return None
            waiting = st.busy and talk["owned"] and talk["away"]
            if waiting:
                if talk["cancelled"]:
                    return None
                self.interrupt_locked()
            self.waiters.add(waiter)
        token = None
        try:
            if waiting:
                deadline = time.monotonic() + 20
                while st.busy and not retired() and time.monotonic() < deadline:
                    time.sleep(0.05)
            token = st.claim_turn(voice=talk, retired=lambda: retired() or waiter not in self.waiters)
            if token is None:
                with st.lock:
                    if retired() or waiter not in self.waiters:
                        return None
                raise busy_error("我还在忙上一件事，等我做完再说吧。")
            return token
        finally:
            with st.lock:
                self.waiters.discard(waiter)
            if token is None:
                self.schedule()  # 等待重拨接手时又挂断了

    def take(self) -> str | None:
        """只有前台持有者在真正准备 resume 时取走；听写失败不吞掉任务。"""
        with self.st.lock:
            if self.talk["cancelled"]:
                return None  # 听写期间按了停止，和本来没有待续任务（空串）不同
            task, self.talk["task"] = self.talk["task"], ""
            chat_id, self.chat_id = self.chat_id, None
            self.queued = None
            if chat_id is None or chat_id == getattr(self.st, "chat_id", None):
                return task
        checkup.mark(None, "voice_call", "skipped", "对话已切换，原任务保留在任务页")
        return ""

    def complete(self, result):
        """说话打断的两种执行者都归还同一任务，不把停止说明记作完成。"""
        with self.st.lock:
            interrupted = self.talk["interjected"] and not self.talk["cancelled"]
            parked = interrupted and result.status == STOPPED and bool(result.task_id)
            if parked:
                self.talk["task"] = result.task_id
                self.chat_id = getattr(self.st, "chat_id", None)
        self.st.turn_end(result, interjected=interrupted)
        return parked

    def _ready_locked(self):
        return not self.st.busy and not self.waiters and self.talk["away"] and bool(self.talk["task"])

    def schedule(self):
        with self.st.lock:
            if self.queued is not None or not self._ready_locked():
                return
            ticket = self.queued = object()
        try:
            self.start_worker(lambda: self._resume(ticket))
        except Exception:  # noqa: BLE001
            with self.st.lock:
                if self.queued is ticket:
                    self.queued = None
            checkup.fell_back("voice_call", "挂断续做线程未能启动，保留任务等待接手")

    def _resume(self, ticket):
        st = self.st
        token = st.claim_turn(voice=self.talk, away=True,
                              retired=lambda: self.queued is not ticket or not self._ready_locked())
        if token is None:
            with st.lock:
                if self.queued is not ticket:
                    return
                self.queued = None
            self.schedule()  # 可能在竞争失败到释放凭证之间又空闲了
            return
        try:
            task_id = self.take()
            if not task_id:
                return
            agent = st.agent
            st.turn_begin()

            def on_step(step):
                st.record_active_task(step)
                st.turn_step(step.kind)

            result = agent.resume(task_id, on_step=on_step, should_stop=st.stop_event.is_set)
            if not self.complete(result) and result.status != STOPPED and result.answer:
                agent.log_turn("（挂了电话，她接着做完电话里交代的事）", result.answer, result)
        except Exception:  # noqa: BLE001
            checkup.fell_back("voice_call", "挂断后续做失败，请在任务页确认进度")
        finally:
            self.finish_turn(token, voice=self.talk)
