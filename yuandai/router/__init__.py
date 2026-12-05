"""远黛自己的模型路由（docs/PLAN_ROUTER.md，12-05 他说“做”）。第一阶段：

  rank.py   每个模型多强：名字看出来的先天分 + 在她这里的实测（成没成、会不会用工具、检查员判的对错）→ 强 / 一般 / 弱
  grade.py  这件事难不难、要不要紧：要紧 / 复杂 / 一般 / 简单（规则，不额外问模型）

用的地方：routing.RoutedLLM（弱的往后放、记下这次谁答的）、agent._route_by_grade（要紧的、复杂的换强的）、
models.served_by（magpie 说的真实模型、第一个字多久）、api_health.record / judge（记下来算分）。
"""
