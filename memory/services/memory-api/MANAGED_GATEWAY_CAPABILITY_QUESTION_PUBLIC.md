# 公开提问复制稿

入口：[supabase/supabase · Discussions](https://github.com/supabase/supabase/discussions)。选择 **New discussion → Questions**。只分别复制下方两个代码块，不复制本页说明。

## 标题

```text
Supported read-only native-session validation source for a final PostgREST RPC check?
```

## 正文

```markdown
Is there a supported, read-only source of complete native session eligibility for a narrowly exposed PostgreSQL RPC on managed Supabase?

### Intended contract

A trusted gateway would use one explicitly registered, non-anonymous, non-OAuth service-user session, with short-lived access tokens. It must not gain admin/service_role privileges, collect token secrets, or change ordinary users' login behavior just to perform this check.

The RPC needs a native-eligibility check **after its business lock waits and before returning for transaction completion**, in addition to its own registration and business-authorization checks. This is checkpoint semantics: native invalidation after a correctly established final check may still precede the in-flight transaction's COMMIT. We are **not** asking for continuous native validity through durable COMMIT or a hard transaction-completion deadline.

Calling an Auth endpoint before the RPC leaves a business-wait window; checking after the RPC response cannot roll back a transaction that may already have committed. A cached or client-supplied policy copy would not establish current native eligibility at the final check.

### What the public reference establishes, and what remains unclear

For the scoped public reference `supabase/auth@387e91f37e00b64b9060352988066bbb685f6e45`:

- [GET /user routing](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/api.go#L281-L291) deliberately allows OAuth-client access tokens.
- [Bearer authentication](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/auth.go#L34-L64) does verify a token, load user/session state and reject banned users. I am not treating getUser as merely local JWT decoding, nor assuming that it applies every refresh/session policy to an already-issued access token.
- The [public Settings response](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/settings.go#L34-L84) does not expose the complete effective session-policy inputs needed here.

This is a capability/design question, **not a report of observed hosted behavior or a claimed vulnerability**. The reference is not asserted to identify any deployed build. No project identifiers, configuration values, credentials or user data are needed for this question.

### Questions

1. Is there a supported narrow API or SQL-callable mechanism that can evaluate a specified native session/user association, current ban/non-OAuth status and all applicable native validity rules, including NotAfter, timebox, inactivity, low-AAL/MFA and single-session/tag rules, without granting broad access to managed Auth tables?
2. If the intended solution requires policy inputs, is there a supported **server-side field-projected, non-secret view of effective Auth session policy**, and a documented way to associate it with the native-data observation and actual running policy version? A full Auth configuration response followed by client-side filtering is not suitable.
3. If that contract is not available on managed Supabase, would it require a change inside Auth or a materially different integration boundary? A pointer to the supported contract or limitations would help avoid implementing an incomplete verifier or relying on a projection that the platform does not maintain.

I am not asking to export refresh tokens/HMAC keys, use an admin token as a session checker, install triggers on managed Auth tables, or weaken native checks. Guidance about the supported capability boundary would be sufficient.
```
