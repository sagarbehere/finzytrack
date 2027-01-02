// The operations that read, and are served as `POST` because what they ask does not fit in an address (S2538; shared-
// layer §2.3). Only these may be cached, aborted and asked again by the API layer (`api.postRead`, `postReadQuery`):
// every other `POST` may change something, and is sent once and never cut short (`api.post`). The list is closed and
// written by hand, because the contract's `x-ft-writes: none` does not say it: a stage, a propose and the quit's begin
// say `none` too. A test holds each path to `kind: "query"` in `contracts/operations.json`, and `api.postRead` refuses
// any other path when it is called.
import type { paths } from './generated/openapi'

export const POST_READS = ['/api/w/{ws}/ops/dashboards.run'] as const

export type PostReadPath = (typeof POST_READS)[number]
export type PostReadParams<P extends PostReadPath> = paths[P]['post']['parameters']
export type PostReadBody<P extends PostReadPath> = NonNullable<
  paths[P]['post']['requestBody']
>['content']['application/json']
export type PostReadData<P extends PostReadPath> =
  paths[P]['post']['responses'][200]['content']['application/json']['data']

export function isPostRead(path: string): path is PostReadPath {
  return (POST_READS as readonly string[]).includes(path)
}
