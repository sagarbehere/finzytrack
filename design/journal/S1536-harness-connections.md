# S1536: the acceptance harness sends each request to the sidecar on a connection of its own

## Brief
- Policy question (PROCESS.md §3.1): (1) no new mechanism and no write outcome; the harness stops using one, kept-alive connections to its sidecar. (2) No fix rounds in this family (S0175, S0194, S0273 built the route guard). (3) One inference goes: that an idle connection in the client's pool is still open. Nothing replaces it. (4) Setups: the Playwright runs, local and CI.
- Goal: no request of the harness goes out on a connection the sidecar may be closing. Closes BL-2548 (the row is on `lane/dashboards`; a later merge there closes it), with its second question, the stylesheet error: settled, below under "The stylesheet error". Seen twice: `gh run view 53107885606` and `gh run view 53177802360`, first attempts, both `e2e/accounts.spec.ts:35`.
- Implements: EP-33, EP-28, EP-29, PROCESS.md §9.5. Capabilities: none. Invariants touched: none (INV-24's guard keeps its rules).
- Kind and weight: test harness, Light. Write path: none. Dependencies added: none. Boards: none.
- Acceptance tests: the three `[BL-2548]` tests in `frontend/e2e/harness.spec.ts`.
- Neighbours: everything of the harness that talks to the sidecar: the route guard (the page's `/api`) and the `request` fixture, both changed. The LLM stub answers in HTTP/1.0 and closes after each answer, so it has no idle connection. The browser's own connections to the preview server are the browser's. `page.request` and `context.request` stay uncovered, as before (BL-0071); no spec uses them.
- Expected doc impact: the harness's own header comment.
- Open questions: none.

## Cause, proven
- **The numbers.** The sidecar sets no keep-alive time, so uvicorn's default holds: it closes a connection 5 s after its last answer. It announces no time in its answers. Playwright's request client (1.64.0, `APIRequestContext`) sends through a Node agent with `keepAlive: true` and no idle limit, so it reuses a connection until it has read the sidecar's close. A request written between the sidecar's close and that read is reset.
- **Why this test.** It reads the accounts, then runs axe and walks the tree by keyboard with no request, then opens Transactions, which reads four things at once. On the CI runner that pause is 5 s. From the two runs' traces, each connection's idle time when the next request was written on it (the client keeps the newest freed connection for the first request):

  | Run | Request | Idle since its connection's last answer | Result |
  |---|---|---|---|
  | `gh run view 53107885606`, webkit | `changes.save_guard` | 4,985 ms | `read ECONNRESET` |
  | `gh run view 53177802360`, chromium | `transactions.list` | 4,999 ms | `socket hang up` |
  | `gh run view 53177802360`, chromium | `transactions.totals` | 5,006 ms | `socket hang up` |

  The times are the client's: the trace notes a request just before it is written. In the second run the next two requests, 7 ms later, opened new connections and were answered. Which connection each request took is worked out from the client's rule, not stated in the trace.
- **Forced, without waiting:** a server that resets a connection as its second request arrives gives `read ECONNRESET`, one that closes it gives `socket hang up (ECONNRESET)`: CI's two texts.
- The real window is not in question: a browser deals with this race itself, by sending the request again on a new connection, which RFC 9112 §9.3.1 allows by itself only for idempotent methods. What each engine does for a POST, as the verifier measured it, is BL-1587: Chromium sends it again, WebKit on Linux uses a new connection, WKWebView is not measured.

## The stylesheet error (BL-2548's second question): settled, a follow-on of the failure, not a fault of its own
Playwright's screenshot of a failed test (`screenshot: 'only-on-failure'`, CI only) adds an empty `<style>` (`body {}`) to the page in WebKit to settle animations (`inPagePrepareForScreenshots`), and WebKit applies the page's CSP to it. So any failed WebKit test on CI on a page with the app's CSP reports it; the harness's listener is still on when the screenshot is taken. In the run it came 34 ms after the test's After Hooks began. Shown alone: see the Hand-off. Nothing changed for it: it only appears beside a real failure.

## Decisions
- **`connection: close` on each request to the sidecar** (agent). Playwright honours it: it is sent as given. The client alone does not drop the connection: with a server that ignored the header, it kept and reused it. The sidecar's HTTP library (h11) answers `connection: close` whenever asked and closes, and on that answer the client drops the connection. The tests hold both halves: the client's against a server that leaves the closing to it, the sidecar's answer against the real one.
- Rejected: `maxRetries` (a POST could be done twice; a GET's retry hides a sidecar that drops connections); a longer keep-alive in the sidecar (product code, and only moves the moment); a new request context per request (its own cookies and trace, for the same result).
- The `request` fixture had the same fault and has the same fix.

## Hand-off
- Tests first: on 320b0e53's harness, in Chromium and WebKit, the two tests of the fix fail (`route.fetch: read ECONNRESET` on the second request; no `connection: close` in the sidecar's answer); the third, that a reset during a request is thrown after one try, passes there and with the fix (a regression guard). The first test's failure on the base also shows that an error the guard throws fails the test.

  | Check | Must-not-pass test (`frontend/e2e/harness.spec.ts`) |
  |---|---|
  | A forwarded request goes out on a new connection, closed after its answer | "each forwarded request has a connection of its own, closed after its answer" |
  | A connection reset during a request is still an error, for GET and POST, and the request is sent once | "a sidecar that resets a connection during a request still fails the test, and is asked once" |
  | The `request` fixture too, also when a test asks for keep-alive; the real sidecar says it closes | "the request fixture's requests to the sidecar each have a connection of their own" |

- The stylesheet error shown alone: a page with `style-src 'self'` and `page.screenshot({ caret: 'initial' })`, as Playwright's runner calls it, reports that text in WebKit and nothing in Chromium.
- Cost: 0.39 ms a request in place of 0.23 ms (2,000 requests in a row to a local server on the mini PC). The whole Playwright suite sends the sidecars about 3,250 requests, so about half a second in all, of 14.6 minutes.
- Mutants, new regexes in the product, population: none.

## Verifier
- Round 1, head `1e73bba9`: PASS WITH FINDINGS (0 High, 0 Medium, 1 Low). Attacks: among them that one connection carries one request and nothing is sent twice; the three tests passed 90 of 90 runs. No confirming round (IMP-0157).

| ID | Severity | Class | Disposition |
|---|---|---|---|
| V1 | Low | d | BL-2548's question about the stylesheet error was not said to be settled where a reader of the row looks. Said in the Goal, the section's heading and the landing's message. |

Filed from its measurements of the real browsers: BL-1587, for the save flow.

## Retro
- Build 60 min, fix 10 min, 1 verifier rounds, findings 0H/0M/1L. Cheaper gate: none; a race of some milliseconds at 5 s is found by reading the client's and the server's keep-alive rules together. Process checks: privacy scan 0 catch / 1 false positive (bare CI run numbers in a table; the README's form used).
