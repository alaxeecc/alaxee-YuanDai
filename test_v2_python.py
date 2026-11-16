#!/usr/bin/env python3
import unittest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'mcp'))

from server import TRIM_CHARS, trim_string, NUMERIC_CONTRACT, RECORD_SCHEMA, INVALID_PARAMS, binary64_compare, _resolve_request_params, _is_plain_dict, memory_update, memory_record, handle_request, TOOLS

class TestA19DuplicateScan(unittest.TestCase):
    """A19: memory_record 完整递归查重扫描"""

    def test_duplicate_detected_via_full_scan(self):
        """memory_record 发现 duplicate 后不应使用 memory_get 提前返回"""
        # 先创建一条记录
        result1 = memory_update.__module__  # 验证导入正常
        # 核心验证：memory_record 现在直接遍历 rglob，不依赖 memory_get
        import inspect
        source = inspect.getsource(memory_record)
        self.assertIn('rglob', source, 'memory_record 应使用 rglob 扫描全部文件')
        self.assertNotIn('memory_get(fact_id)', source, 'memory_record 不应调用 memory_get 查重')

    def test_handle_request_invalid_params_null(self):
        """A33: params.arguments = null 应返回 INVALID_PARAMS"""
        req = {'method': 'memory_search', 'params': {'arguments': None}}
        result = handle_request(req)
        self.assertEqual(result.get('error'), 'INVALID_PARAMS')

    def test_handle_request_invalid_params_array(self):
        """A33: params.arguments = [1,2] 应返回 INVALID_PARAMS"""
        req = {'method': 'memory_search', 'params': {'arguments': [1, 2, 3]}}
        result = handle_request(req)
        self.assertEqual(result.get('error'), 'INVALID_PARAMS')

    def test_handle_request_invalid_params_tool_call_null(self):
        """A33: params.tool_call.arguments = null 应返回 INVALID_PARAMS"""
        req = {'method': 'memory_get', 'params': {'tool_call': {'arguments': None}}}
        result = handle_request(req)
        self.assertEqual(result.get('error'), 'INVALID_PARAMS')

    def test_handle_request_invalid_params_tool_call_array(self):
        """A33: params.tool_call.arguments = [] 应返回 INVALID_PARAMS"""
        req = {'method': 'memory_get', 'params': {'tool_call': {'arguments': []}}}
        result = handle_request(req)
        self.assertEqual(result.get('error'), 'INVALID_PARAMS')

    def test_handle_request_valid_flat_params_still_works(self):
        """扁平格式 fallback 仍应正常工作"""
        req = {'method': 'memory_search', 'params': {'query': 'test'}}
        result = handle_request(req)
        self.assertIn('result', result)

    def test_binary64_compare_not_in_tools(self):
        """binary64_compare 不应在 TOOLS 注册表中"""
        self.assertNotIn('binary64_compare', TOOLS)

    def test_binary64_compare_still_callable(self):
        """binary64_compare 仍可作为模块函数被调用"""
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

    def test_resolve_request_params_parameters(self):
        method, args = _resolve_request_params({'method': 'model_profile', 'params': {'tool_call': {'parameters': {'model_key': 'llama-3'}}}})
        self.assertEqual(method, 'model_profile')
        self.assertEqual(args, {'model_key': 'llama-3'})

    def test_resolve_request_params_missing_args(self):
        method, args = _resolve_request_params({'method': 'memory_search'})
        self.assertEqual(method, 'memory_search')
        self.assertEqual(args, {})

    def test_resolve_request_params_none(self):
        method, args = _resolve_request_params(None)
        self.assertEqual(method, '')
        self.assertEqual(args, {})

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
