"""离线通话测试：只换两个推理入口，保留 Pipecat 的音频缓冲、音量、停顿和打断状态机。"""
import sys
from types import ModuleType


def _vad(**kwargs):
    from array import array

    from pipecat.audio.vad.vad_analyzer import VADAnalyzer

    class RecordingVAD(VADAnalyzer):
        def num_frames_required(self):
            return self.sample_rate * 32 // 1000

        def voice_confidence(self, buffer):
            # ready.wav 的静音尾段峰值不超过 32。音量平滑和最短说话时间仍由基类判断。
            return float(max(map(abs, array('h', buffer)), default=0) > 100)

    return RecordingVAD(**kwargs)


def _turn(**kwargs):
    from pipecat.audio.turn.smart_turn.base_smart_turn import BaseSmartTurn

    class RecordingTurn(BaseSmartTurn):
        def _predict_endpoint(self, audio_array):
            # 测试录音是独立的一句话。未完的文字仍需经过 PatientTurnStop 的续等逻辑。
            return {'prediction': 1, 'probability': 1.0}

    return RecordingTurn(**kwargs)


def install():
    # 在导入 voice_pipeline 之前接管构造器。不要在没装语音组件的测试环境提前导入 pipecat。
    for name, attr, factory in (
        ('pipecat.audio.vad.silero', 'SileroVADAnalyzer', _vad),
        ('pipecat.audio.turn.smart_turn.local_smart_turn_v3', 'LocalSmartTurnAnalyzerV3', _turn),
    ):
        # pytest 和显式导入 tests.conftest 可能各执行一次；只接受相同的替身。
        if getattr(sys.modules.get(name), attr, None) is factory:
            continue
        if name in sys.modules:
            raise RuntimeError(f'离线通话夹具安装太晚：{name}')
        module = ModuleType(name)
        setattr(module, attr, factory)
        sys.modules[name] = module
