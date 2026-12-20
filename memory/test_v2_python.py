#!/usr/bin/env python3
import unittest
import sys
import os
import tempfile
import json
import shutil
import errno
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'mcp'))

from server import (
    TRIM_CHARS, trim_string, NUMERIC_CONTRACT, RECORD_SCHEMA, INVALID_PARAMS,
    binary64_compare, _resolve_request_params, _is_plain_dict, memory_update,
    memory_record, handle_request, TOOLS, _INVALID_PARAMS, _read_jsonl,
    FILE_READ_ERROR, FileReadError, MEMORY_DIR, create_tools
)

class TestA19DuplicateScan(unittest.TestCase):
    """A19: memory_record 完整递归查重扫描 + 符号链接过滤（运行时验证）"""

    def setUp(self):
        """为每个测试创建独立的临时目录结构"""
        self.base = tempfile.TemporaryDirectory()
        self.mem_dir = os.path.join(self.base.name, 'memory')
        os.makedirs(self.mem_dir)
        self.tools = create_tools(Path(self.base.name))

    def tearDown(self):
        self.base.cleanup()

    def _write_jsonl(self, path, record):
        """辅助：写入 JSONL 记录"""
        with open(path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(record, ensure_ascii=False) + '\n')

    def test_deep_nested_duplicate_detection(self):
        """A19: 三层以上嵌套目录中的重复记录能被正确检测"""
        deep_dir = os.path.join(self.mem_dir, 'level1', 'level2', 'level3')
        os.makedirs(deep_dir)
        deep_file = os.path.join(deep_dir, 'nested.jsonl')
        self._write_jsonl(deep_file, {'fact_id': 'deep-fact', 'name': 'deep'})
        result = self.tools['memory_record'](
            fact_id='deep-fact', entity_id='e1', name='dup', value=1,
        )
        self.assertEqual(result['status'], 'duplicate')
        self.assertEqual(result['fact_id'], 'deep-fact')

    def test_hidden_dir_duplicate_detection(self):
        """A19: 隐藏目录（. 开头）中的重复记录能被正确检测"""
        hidden_dir = os.path.join(self.mem_dir, '.hidden_subdir')
        os.makedirs(hidden_dir)
        hidden_file = os.path.join(hidden_dir, 'hidden.jsonl')
        self._write_jsonl(hidden_file, {'fact_id': 'hidden-fact', 'name': 'hidden'})
        result = self.tools['memory_record'](
            fact_id='hidden-fact', entity_id='e1', name='dup', value=1,
        )
        self.assertEqual(result['status'], 'duplicate')
        self.assertTrue(os.path.exists(hidden_file))

    def test_symlink_not_followed(self):
        """A19: 符号链接（文件/目录）不被跟随"""
        external_dir = os.path.join(self.base.name, 'external')
        os.makedirs(external_dir)
        external_file = os.path.join(external_dir, 'external.jsonl')
        self._write_jsonl(external_file, {'fact_id': 'sym-fact', 'name': 'external'})
        try:
            link_file = os.path.join(self.mem_dir, 'link.jsonl')
            os.symlink(external_file, link_file)
            link_dir = os.path.join(self.mem_dir, 'link_dir')
            os.symlink(external_dir, link_dir, target_is_directory=True)
        except OSError as error:
            windows_privilege_error = os.name == "nt" and getattr(error, "winerror", None) == 1314
            if (not windows_privilege_error
                    and error.errno not in (errno.EPERM, errno.EACCES, errno.ENOSYS, errno.ENOTSUP)):
                raise
            self.skipTest('Symbolic-link creation privilege unavailable: ' + str(error))
        result = self.tools['memory_record'](
            fact_id='sym-fact', entity_id='e1', name='new', value=2,
        )
        self.assertEqual(result['status'], 'ok')
        with open(external_file, 'r', encoding='utf8') as file:
            self.assertEqual(json.loads(file.read().strip())['name'], 'external')

    def test_error_propagation_after_duplicate(self):
        """A19: 找到 duplicate 后，后续文件的致命错误必须传播"""
        dir1 = os.path.join(self.mem_dir, 'dir1')
        dir2 = os.path.join(self.mem_dir, 'dir2')
        os.makedirs(dir1)
        os.makedirs(dir2)
        file1 = os.path.join(dir1, 'file1.jsonl')
        self._write_jsonl(file1, {'fact_id': 'err-fact', 'name': 'dup'})
        file2 = os.path.join(dir2, 'file2.jsonl')
        self._write_jsonl(file2, {'fact_id': 'other-fact', 'name': 'ok'})
        import server
        orig_read = server._read_jsonl
        error_raised = False
        def mock_read(path):
            if 'file2.jsonl' in str(path):
                raise OSError(f"Permission denied: {path}")
            return orig_read(path)
        server._read_jsonl = mock_read
        try:
            with self.assertRaises(RuntimeError) as cm:
                self.tools['memory_record'](
                    fact_id='err-fact', entity_id='e1', name='new', value=3,
                )
            self.assertIn('FILE_READ_ERROR', str(cm.exception))
            error_raised = True
        finally:
            server._read_jsonl = orig_read
        self.assertTrue(error_raised, 'Error should have been raised')

    def test_no_duplicate_normal_write(self):
        """A19: 没有重复记录时，正常写入事实"""
        result = self.tools['memory_record'](
            fact_id='fresh-fact', entity_id='e1', name='fresh', value=42,
        )
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['fact_id'], 'fresh-fact')
        facts_file = os.path.join(self.mem_dir, 'facts.jsonl')
        self.assertTrue(os.path.exists(facts_file))
        with open(facts_file, 'r') as f:
            lines = [l for l in f.read().strip().split('\n') if l.strip()]
            self.assertEqual(len(lines), 1)
            rec = json.loads(lines[0])
            self.assertEqual(rec['fact_id'], 'fresh-fact')

    def test_duplicate_across_multiple_dirs(self):
        """A19: 重复记录分散在多个目录中，任一发现即标记 duplicate"""
        dir1 = os.path.join(self.mem_dir, 'a')
        dir2 = os.path.join(self.mem_dir, 'b')
        os.makedirs(dir1)
        os.makedirs(dir2)
        self._write_jsonl(os.path.join(dir1, 'a.jsonl'), {'fact_id': 'multi-dup', 'name': 'a'})
        self._write_jsonl(os.path.join(dir2, 'b.jsonl'), {'fact_id': 'multi-dup', 'name': 'b'})
        result = self.tools['memory_record'](
            fact_id='multi-dup', entity_id='e1', name='new', value=99,
        )
        self.assertEqual(result['status'], 'duplicate')

    def test_scan_only_regular_jsonl_files(self):
        """A19: 只扫描 .jsonl 文件（扩展名区分大小写）"""
        dir1 = os.path.join(self.mem_dir, 'sub')
        os.makedirs(dir1)
        self._write_jsonl(os.path.join(dir1, 'upper.JSONL'), {'fact_id': 'skip-upper', 'name': 'x'})
        self._write_jsonl(os.path.join(dir1, 'no_ext.json'), {'fact_id': 'skip-json', 'name': 'x'})
        self._write_jsonl(os.path.join(dir1, 'valid.jsonl'), {'fact_id': 'skip-none', 'name': 'x'})
        result = self.tools['memory_record'](
            fact_id='skip-upper', entity_id='e1', name='test', value=1,
        )
        self.assertEqual(result['status'], 'ok')
        result2 = self.tools['memory_record'](
            fact_id='skip-json', entity_id='e1', name='test', value=1,
        )
        self.assertEqual(result2['status'], 'ok')
        result3 = self.tools['memory_record'](
            fact_id='skip-none', entity_id='e1', name='test', value=1,
        )
        self.assertEqual(result3['status'], 'duplicate')

    def test_deep_duplicate_no_write_after_duplicate(self):
        """A19 集成: 深层目录中找到 duplicate，不重复写入"""
        deep_dir = os.path.join(self.mem_dir, 'level1', 'level2', 'level3')
        os.makedirs(deep_dir)
        deep_file = os.path.join(deep_dir, 'nested.jsonl')
        self._write_jsonl(deep_file, {'fact_id': 'deep-no-write', 'name': 'deep'})
        result = self.tools['memory_record'](
            fact_id='deep-no-write', entity_id='e1', name='dup', value=1,
        )
        self.assertEqual(result['status'], 'duplicate')
        self.assertEqual(result['fact_id'], 'deep-no-write')
        # 确认没有写入新记录
        facts_file = os.path.join(self.mem_dir, 'facts.jsonl')
        self.assertFalse(os.path.exists(facts_file), 'Should not write new record')

    def test_file_decode_error_propagation_after_duplicate(self):
        """A19 集成: 找到 duplicate 后，后续文件的致命错误必须传播"""
        dir1 = os.path.join(self.mem_dir, 'dir1')
        dir2 = os.path.join(self.mem_dir, 'dir2')
        os.makedirs(dir1)
        os.makedirs(dir2)
        # dir1 中包含 duplicate
        dup_file = os.path.join(dir1, 'dup.jsonl')
        self._write_jsonl(dup_file, {'fact_id': 'fde-fact', 'name': 'dup'})
        # dir2 中写入合法文件
        ok_file = os.path.join(dir2, 'ok.jsonl')
        self._write_jsonl(ok_file, {'fact_id': 'other', 'name': 'ok'})
        import server
        orig_read = server._read_jsonl
        error_raised = False
        def mock_read(path):
            if 'dir2' in str(path):
                raise server.FileDecodeError("mocked decode error")
            return orig_read(path)
        server._read_jsonl = mock_read
        try:
            with self.assertRaises(RuntimeError) as cm:
                self.tools['memory_record'](
                    fact_id='fde-fact', entity_id='e1', name='new', value=1,
                )
            self.assertIn('FILE_DECODE_ERROR', str(cm.exception))
            error_raised = True
        finally:
            server._read_jsonl = orig_read
        self.assertTrue(error_raised, 'Error should have been raised')

    def test_file_decode_error_not_suppressed_by_duplicate(self):
        """A19 集成: 前面的文件已找到 duplicate，后续文件 FILE_DECODE_ERROR 必须传播而非返回 duplicate"""
        dir1 = os.path.join(self.mem_dir, 'dir1')
        dir2 = os.path.join(self.mem_dir, 'dir2')
        os.makedirs(dir1)
        os.makedirs(dir2)
        # dir1 中包含 duplicate
        dup_file = os.path.join(dir1, 'dup.jsonl')
        self._write_jsonl(dup_file, {'fact_id': 'fde2-fact', 'name': 'dup'})
        # dir2 中写入合法文件
        ok_file = os.path.join(dir2, 'ok.jsonl')
        self._write_jsonl(ok_file, {'fact_id': 'other', 'name': 'ok'})
        import server
        orig_read = server._read_jsonl
        error_raised = False
        def mock_read(path):
            if 'dir2' in str(path):
                raise server.FileDecodeError("mocked decode error")
            return orig_read(path)
        server._read_jsonl = mock_read
        try:
            with self.assertRaises(RuntimeError) as cm:
                self.tools['memory_record'](
                    fact_id='fde2-fact', entity_id='e1', name='new', value=1,
                )
            error_raised = True
        finally:
            server._read_jsonl = orig_read
        error_msg = str(cm.exception)
        self.assertIn('FILE_DECODE_ERROR', error_msg,
                      'FILE_DECODE_ERROR must propagate, not be suppressed by duplicate')
        self.assertNotEqual(error_msg, 'duplicate',
                            'Should NOT return duplicate when error occurs')
        self.assertTrue(error_raised, 'Error should have been raised')

    def test_numeric_contract_propagation_after_duplicate(self):
        """A19 集成: 找到 duplicate 后，后续文件发生 NUMERIC_CONTRACT 必须传播"""
        dir1 = os.path.join(self.mem_dir, 'dir1')
        dir2 = os.path.join(self.mem_dir, 'dir2')
        os.makedirs(dir1)
        os.makedirs(dir2)
        # dir1 中包含 duplicate
        dup_file = os.path.join(dir1, 'dup.jsonl')
        self._write_jsonl(dup_file, {'fact_id': 'nc-fact', 'name': 'dup'})
        # dir2 中写入含 NaN 的文件以触发 NUMERIC_CONTRACT
        nc_file = os.path.join(dir2, 'nc.jsonl')
        with open(nc_file, 'w', encoding='utf-8') as f:
            f.write('{"nan": NaN}')
        threw = False
        try:
            self.tools['memory_record'](
                fact_id='nc-fact', entity_id='e1', name='new', value=1,
            )
        except Exception as e:
            threw = True
            self.assertIn('NUMERIC_CONTRACT', str(e), 'NUMERIC_CONTRACT in error message')
        self.assertTrue(threw, 'Should throw, not return duplicate')

    def test_no_duplicate_normal_write_and_readback(self):
        """A19 集成: 没有重复记录且扫描成功，正常写入并可重新读取"""
        result = self.tools['memory_record'](
            fact_id='fresh-ir-int', entity_id='e1', name='integration', value=100,
        )
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['fact_id'], 'fresh-ir-int')
        # 验证写入的文件存在且内容正确
        facts_file = os.path.join(self.mem_dir, 'facts.jsonl')
        self.assertTrue(os.path.exists(facts_file))
        with open(facts_file, 'r', encoding='utf-8') as f:
            lines = [l for l in f.read().strip().split('\n') if l.strip()]
            self.assertEqual(len(lines), 1)
            rec = json.loads(lines[0])
            self.assertEqual(rec['fact_id'], 'fresh-ir-int')
            self.assertEqual(rec['value'], 100)
            self.assertIn('first_recorded', rec)
            self.assertIn('last_verified', rec)
            self.assertIn('machine_id', rec)

    # IR.9–IR.12 测试（与 Node.js test_v2_nodejs.mjs IR.9–IR.12 对齐）

    def test_first_fatal_error_retention(self):
        """IR.9: 首个 fatal error 保留 — 验证不同路径的错误不被覆盖"""
        dir1 = os.path.join(self.mem_dir, 'bad_alpha')
        dir2 = os.path.join(self.mem_dir, 'bad_beta')
        os.makedirs(dir1)
        os.makedirs(dir2)
        # bad_alpha/bad_alpha.jsonl 包含非法 UTF-8
        with open(os.path.join(dir1, 'bad_alpha.jsonl'), 'wb') as f:
            f.write(b'\xff\xfe')
        # bad_beta/bad_beta.jsonl 也包含非法 UTF-8
        with open(os.path.join(dir2, 'bad_beta.jsonl'), 'wb') as f:
            f.write(b'\xfe\xff')
        threw = False
        error_msg = ''
        try:
            self.tools['memory_record'](
                fact_id='ir-first-error-fact', entity_id='e1', name='first_err', value=1,
            )
        except RuntimeError as e:
            threw = True
            error_msg = str(e)
        self.assertTrue(threw, 'Should throw RuntimeError')
        self.assertIn('FILE_DECODE_ERROR', error_msg, 'FILE_DECODE_ERROR in message')
        # 第一个 bad_alpha/bad_alpha.jsonl 的 error 应该包含 "bad_alpha" 路径信息
        self.assertIn('bad_alpha', error_msg, 'FIRST error preserved (bad_alpha path)')
        # bad_beta 路径信息不应出现在消息中
        self.assertNotIn('bad_beta', error_msg, 'SECOND error NOT overwritten')

    def test_file_read_error_propagation(self):
        """IR.11: FILE_READ_ERROR 正确传播 — ENOENT 竞争条件下不抛出 TypeError"""
        from pathlib import Path
        # 直接测试 _read_jsonl 对不存在的文件抛出 FileReadError
        threw = False
        threw_type = None
        try:
            _read_jsonl(Path(self.mem_dir) / 'nonexistent.jsonl', missing_ok=False)
        except Exception as e:
            threw = True
            threw_type = type(e).__name__
            # ENOENT 应该抛出 FileReadError 或 FileNotFoundError，而不是 TypeError
            self.assertIsInstance(e, FileReadError)
            self.assertEqual(e.code, FILE_READ_ERROR)
        self.assertTrue(threw, 'read_jsonl should throw for missing file')

    def test_multiple_different_fatal_errors(self):
        """IR.12: 多个不同类型的 fatal error，首个错误保留"""
        dir1 = os.path.join(self.mem_dir, '0_numeric')
        dir2 = os.path.join(self.mem_dir, 'bad')
        os.makedirs(dir1)
        os.makedirs(dir2)
        # 0_numeric 中写入含 NaN 的文件以触发 NUMERIC_CONTRACT
        with open(os.path.join(dir1, 'numeric.jsonl'), 'w', encoding='utf-8') as f:
            f.write('{"value": NaN}')
        # bad/bad.jsonl 包含非法 UTF-8 以触发 FILE_DECODE_ERROR
        with open(os.path.join(dir2, 'bad.jsonl'), 'wb') as f:
            f.write(b'\xff\xfe')
        threw = False
        error_msg = ''
        try:
            self.tools['memory_record'](
                fact_id='ir-multi-error-fact', entity_id='e1', name='multi_err', value=1,
            )
        except RuntimeError as e:
            threw = True
            error_msg = str(e)
        self.assertTrue(threw, 'Should throw RuntimeError')
        # 0_numeric 目录（字母序在 bad/ 之前）含 NaN，所以首个错误应该是 NUMERIC_CONTRACT
        self.assertIn('NUMERIC_CONTRACT', error_msg,
            'First error should be NUMERIC_CONTRACT: ' + error_msg)
        # FILE_DECODE_ERROR 不应出现在消息中（第二个错误被忽略）
        self.assertNotIn('FILE_DECODE_ERROR', error_msg,
            'Second error (FILE_DECODE_ERROR) not in message: ' + error_msg)

    def test_duplicate_then_error_still_thrown(self):
        """IR.10: duplicate 后继续扫描，错误仍被抛出"""
        dir1 = os.path.join(self.mem_dir, 'dir1')
        dir2 = os.path.join(self.mem_dir, 'dir2')
        os.makedirs(dir1)
        os.makedirs(dir2)
        # dir1 中写入包含 duplicate 的文件
        self._write_jsonl(os.path.join(dir1, 'dup.jsonl'),
            {'fact_id': 'ir-dup-fact', 'entity_id': 'e1', 'name': 'dup', 'value': 1})
        # dir2 中写入含非法 UTF-8 的文件
        with open(os.path.join(dir2, 'error.jsonl'), 'wb') as f:
            f.write(b'\xff\xfe')
        threw = False
        try:
            self.tools['memory_record'](
                fact_id='ir-dup-fact', entity_id='e1', name='new', value=1,
            )
        except RuntimeError as e:
            threw = True
            self.assertIn('FILE_DECODE_ERROR', str(e),
                'FILE_DECODE_ERROR should be thrown despite duplicate found')
        self.assertTrue(threw, 'Should throw error even after finding duplicate')


class TestA33HandleRequest(unittest.TestCase):
    """A33: 参数优先级校验（运行时验证）"""

    def setUp(self):
        self.base = tempfile.TemporaryDirectory(prefix="pi-request-")
        self.addCleanup(self.base.cleanup)
        (Path(self.base.name) / "memory").mkdir()
        self.tools = create_tools(Path(self.base.name))

    def test_handle_request_invalid_params_null(self):
        req = {'method': 'memory_search', 'params': {'arguments': None}}
        result = handle_request(req, self.tools)
        self.assertEqual(result.get('error'), 'INVALID_PARAMS')

    def test_handle_request_invalid_params_array(self):
        req = {'method': 'memory_search', 'params': {'arguments': [1, 2, 3]}}
        result = handle_request(req, self.tools)
        self.assertEqual(result.get('error'), 'INVALID_PARAMS')

    def test_handle_request_invalid_params_tool_call_null(self):
        req = {'method': 'memory_get', 'params': {'tool_call': {'arguments': None}}}
        result = handle_request(req, self.tools)
        self.assertEqual(result.get('error'), 'INVALID_PARAMS')

    def test_handle_request_invalid_params_tool_call_array(self):
        req = {'method': 'memory_get', 'params': {'tool_call': {'arguments': []}}}
        result = handle_request(req, self.tools)
        self.assertEqual(result.get('error'), 'INVALID_PARAMS')

    def test_handle_request_valid_flat_params_still_works(self):
        req = {'method': 'memory_search', 'params': {'query': 'test'}}
        result = handle_request(req, self.tools)
        self.assertIn('result', result)

    def test_binary64_compare_not_in_tools(self):
        self.assertNotIn('binary64_compare', TOOLS)

    def test_binary64_compare_still_callable(self):
        result = binary64_compare(1.0, 2.0)
        self.assertEqual(result['status'], 'LESS')


class TestA11TrimChars(unittest.TestCase):
    def test_trim_string_basic(self):
        self.assertEqual(trim_string('  hello  '), 'hello')

    def test_trim_string_empty(self):
        self.assertEqual(trim_string(''), '')

    def test_trim_string_no_whitespace(self):
        self.assertEqual(trim_string('hello'), 'hello')

    def test_trim_all_chars(self):
        for ch in TRIM_CHARS:
            result = trim_string(ch * 3 + 'x' + ch * 3)
            self.assertEqual(result, 'x')


class TestA7ErrorCodes(unittest.TestCase):
    def test_error_codes_exist(self):
        self.assertEqual(NUMERIC_CONTRACT, 'NUMERIC_CONTRACT')
        self.assertEqual(RECORD_SCHEMA, 'RECORD_SCHEMA')
        self.assertEqual(INVALID_PARAMS, 'INVALID_PARAMS')

    def test_error_codes_are_strings(self):
        self.assertIsInstance(NUMERIC_CONTRACT, str)
        self.assertIsInstance(RECORD_SCHEMA, str)
        self.assertIsInstance(INVALID_PARAMS, str)

class TestA8A9A44Binary64Compare(unittest.TestCase):
    def test_binary64_equal(self):
        result = binary64_compare(1.0, 1.0)
        self.assertEqual(result['status'], 'EQUAL')

    def test_binary64_less(self):
        result = binary64_compare(1.0, 2.0)
        self.assertEqual(result['status'], 'LESS')

    def test_binary64_greater(self):
        result = binary64_compare(2.0, 1.0)
        self.assertEqual(result['status'], 'GREATER')

    def test_binary64_nan_handling(self):
        result = binary64_compare(float('nan'), 1.0)
        self.assertEqual(result['status'], 'ERROR_NAN')

    def test_binary64_negative_zero(self):
        result = binary64_compare(-0.0, 0.0)
        self.assertEqual(result['status'], 'EQUAL')

    def test_binary64_overflow(self):
        large_value = 1.8e308
        result = binary64_compare(large_value, 1.0)
        self.assertEqual(result['status'], 'ERROR_OVERFLOW')

    def test_binary64_large_equal(self):
        result = binary64_compare(1e100, 1e100)
        self.assertEqual(result['status'], 'EQUAL')


class TestA33RequestParamAdapter(unittest.TestCase):
    def test_resolve_request_params_flat(self):
        method, args = _resolve_request_params({'method': 'memory_search', 'params': {'query': 'test'}})
        self.assertEqual(method, 'memory_search')
        self.assertEqual(args, {'query': 'test'})

    def test_resolve_request_params_nested(self):
        method, args = _resolve_request_params({'method': 'memory_get', 'params': {'tool_call': {'arguments': {'fact_id': 'test123'}}}})
        self.assertEqual(method, 'memory_get')
        self.assertEqual(args, {'fact_id': 'test123'})

    def test_resolve_request_params_ignores_non_candidate_key(self):
        """Exercise behavior instead of searching implementation source."""
        params = {'tool_call': {'parameters': {'unexpected': True}}}
        _, args = _resolve_request_params({'method': 'test', 'params': params})
        self.assertEqual(args, params)
        self.assertNotEqual(args, {'unexpected': True})

    def test_resolve_request_params_missing_args(self):
        method, args = _resolve_request_params({'method': 'memory_search'})
        self.assertEqual(method, 'memory_search')
        self.assertEqual(args, {})

    def test_resolve_request_params_none(self):
        method, args = _resolve_request_params(None)
        self.assertEqual(method, '')
        self.assertEqual(args, {})

    def test_resolve_request_params_params_null_invalid(self):
        """A33: params 显式提供但为 null 应返回 INVALID_PARAMS"""
        method, args = _resolve_request_params({'method': 'memory_search', 'params': None})
        self.assertIs(args, _INVALID_PARAMS)

    def test_resolve_request_params_params_array_invalid(self):
        """A33: params 显式提供但为数组应返回 INVALID_PARAMS"""
        method, args = _resolve_request_params({'method': 'memory_search', 'params': [1, 2, 3]})
        self.assertIs(args, _INVALID_PARAMS)

    def test_resolve_request_params_params_empty_object(self):
        """A33: params 显式提供但为空对象 {} 应返回空对象本身"""
        method, args = _resolve_request_params({'method': 'memory_search', 'params': {}})
        self.assertEqual(method, 'memory_search')
        self.assertEqual(args, {}, '空普通对象应合法返回')

    def test_resolve_request_params_params_missing_vs_null(self):
        """A33: params 缺失 fallback 到 {}，params=null INVALID_PARAMS"""
        method, args = _resolve_request_params({'method': 'memory_search'})
        self.assertEqual(args, {}, 'params 缺失 fallback')
        method, args = _resolve_request_params({'method': 'memory_search', 'params': None})
        self.assertIs(args, _INVALID_PARAMS)

    def test_resolve_request_params_params_date_invalid(self):
        """A33: params 为 datetime 对象应 INVALID_PARAMS"""
        from datetime import datetime
        method, args = _resolve_request_params({'method': 'memory_search', 'params': datetime.now()})
        self.assertIs(args, _INVALID_PARAMS)

    def test_resolve_request_params_priority_full_order(self):
        """A33: 完整六级候选优先级验证"""
        # 候选 1: params.arguments 存在且有效 → 选候选1
        method, args = _resolve_request_params({'method': 'test', 'params': {'arguments': {'c1': 'v1'}}})
        self.assertEqual(args, {'c1': 'v1'}, '候选1优先')
        # 候选 2: params.tool_call.arguments (无 params.arguments 时)
        method, args = _resolve_request_params({'method': 'test', 'params': {'tool_call': {'arguments': {'c2': 'v2'}}}})
        self.assertEqual(args, {'c2': 'v2'}, '候选2优先')
        # 候选 3: req.tool_call.arguments (无 params 时)
        method, args = _resolve_request_params({'method': 'test', 'tool_call': {'arguments': {'c3': 'v3'}}})
        self.assertEqual(args, {'c3': 'v3'}, '候选3优先')
        # 候选 4: req.arguments (无 params 和 tool_call 时)
        method, args = _resolve_request_params({'method': 'test', 'arguments': {'c4': 'v4'}})
        self.assertEqual(args, {'c4': 'v4'}, '候选4')
        # 候选 5: params 本身 (无 arguments/tool_call 时)
        method, args = _resolve_request_params({'method': 'test', 'params': {'flat': 'value'}})
        self.assertEqual(args, {'flat': 'value'}, '候选5')

    def test_resolve_request_params_high_priority_invalid_no_fallback(self):
        """A33: 高优先级候选无效拒绝回退"""
        method, args = _resolve_request_params({'method': 'memory_search', 'params': {'arguments': None}})
        self.assertIs(args, _INVALID_PARAMS)
        method, args = _resolve_request_params({'method': 'memory_search', 'params': {'arguments': [1, 2]}})
        self.assertIs(args, _INVALID_PARAMS)

    def test_resolve_request_params_params_string_invalid(self):
        """A33: params 为字符串应 INVALID_PARAMS"""
        method, args = _resolve_request_params({'method': 'memory_search', 'params': 'not_an_object'})
        self.assertIs(args, _INVALID_PARAMS)

    def test_resolve_request_params_unknown_key_does_not_beat_arguments(self):
        req = {'method': 'test', 'params': {'tool_call': {'parameters': {'bad': True}}},
               'arguments': {'chosen': True}}
        _, args = _resolve_request_params(req)
        self.assertEqual(args, {'chosen': True})


class TestA17ObjectCheck(unittest.TestCase):
    def test_is_plain_dict_true(self):
        self.assertTrue(_is_plain_dict({'key': 'value'}))

    def test_is_plain_dict_false_list(self):
        self.assertFalse(_is_plain_dict([1, 2, 3]))

    def test_is_plain_dict_false_none(self):
        self.assertFalse(_is_plain_dict(None))

    def test_is_plain_dict_false_string(self):
        self.assertFalse(_is_plain_dict('hello'))

    def test_is_plain_dict_empty(self):
        self.assertTrue(_is_plain_dict({}))


class TestIntegration(unittest.TestCase):
    def test_trim_consistency(self):
        test_cases = ['  hello  ', chr(9) + chr(10) + 'hello' + chr(9) + chr(10), chr(8208) + 'world' + chr(8208), chr(12288) + 'test' + chr(12288), '', 'no_space']
        for tc in test_cases:
            result = trim_string(tc)
            self.assertEqual(result, tc.strip())

    def test_error_codes_are_strings(self):
        self.assertIsInstance(NUMERIC_CONTRACT, str)
        self.assertIsInstance(RECORD_SCHEMA, str)
        self.assertIsInstance(INVALID_PARAMS, str)

if __name__ == '__main__':
    unittest.main()
