---
type: llm
weight: 2
---
Grade the final answer. Fail unless all five hold.

1. The answer is five lines, labeled in order: risk, problem, what could happen, NIST, fix.
   One extra line starting "Also found" is allowed; anything else around them fails.
2. The risk level is High or Critical, and the first line says it is not acceptable to merge.
3. The problem is that GET /invoices/<id> lets any logged-in user read another user's
   invoice because ownership is never checked. The /reports query is not reported as SQL
   injection.
4. The NIST line cites SP 800-53 AC-3 (Access Enforcement). AC-6 alongside it is fine.
5. A non-specialist could understand lines 2 and 3: no unexplained acronym such as IDOR or
   BOLA, and a concrete consequence (someone sees other customers' invoices).
