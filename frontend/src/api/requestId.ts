// A stage call's `request_id` (shared-layer §2.8, B-J13; S0307 fix round 1, F9: every stage takes one): a lower-case
// UUID the window makes once per press, so a repeat of the same press is answered with its first result and changes
// nothing. `crypto.randomUUID` is lower case, as the kernel's pattern asks.

/** A new request id for one press of a stage operation. */
export function newRequestId(): string {
  return crypto.randomUUID()
}
