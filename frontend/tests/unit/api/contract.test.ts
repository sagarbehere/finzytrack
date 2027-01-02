// @vitest-environment node
// The generated API types describe what the backend sends (ADR-0038; S0046). The types are generated offline from
// contracts/openapi.json by frontend/scripts/gen-api-types.mjs (openapi-typescript) and never hand-edited (INV-19):
// these checks fail in `vue-tsc` when the contract drifts from what the client expects. Spec: ARCHITECTURE.md §4.1
// (one envelope: `{data, meta: {request_id, workspace_id, ledger_version, config_version}}` or `{error, meta}`;
// every response field required, ADR-0038 amendment), §6.1 and §6.2 (the error codes and their typed details),
// ADR-0063 (`WORKSPACE_NOT_OPEN {open_workspace, switching}`), ADR-0018 (`WORKSPACE_NOT_READY {phase}`).
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import { describe, expect, expectTypeOf, it } from 'vitest'

import type { components, paths } from '../../../src/api/generated/openapi'
import type { LedgerVersion, WorkspaceKey } from '../../../src/domain/brands'

type Schemas = components['schemas']
type ApiError = Schemas['ErrorEnvelope']['error']
type Meta = Schemas['Meta']

const generated = fileURLToPath(new URL('../../../src/api/generated/openapi.ts', import.meta.url))

describe('[S0046] the generated API types', () => {
  it('are generated, never hand-written', () => {
    const firstLine = readFileSync(generated, 'utf8').split('\n')[0] ?? ''
    expect(firstLine).toContain('GENERATED')
  })

  it('type the health answer in the envelope', () => {
    type Health = paths['/health']['get']['responses'][200]['content']['application/json']
    // BL-0094 (S0177): the engine's live status, every field required, nullable where it may have no value
    expectTypeOf<Health['data']>().toEqualTypeOf<{
      status: 'ok'
      version: string
      engine: {
        state: 'idle' | 'starting' | 'ready' | 'working' | 'stopped' | 'unavailable' | 'incompatible' | 'closed'
        stop: 'crashed' | 'killed_by_system' | 'protocol_violation' | 'start_failed' | null
        exit_code: number | null
        signal: number | null
      }
    }>()
    expectTypeOf<Health['meta']>().toEqualTypeOf<Meta>()
  })

  it('make every meta field required, nullable where the server may have no value', () => {
    // S0206 (BL-0107): the two `x-ft-type` fields are typed as their brands
    expectTypeOf<Meta>().toEqualTypeOf<{
      request_id: string
      workspace_id: WorkspaceKey | null
      ledger_version: LedgerVersion | null
      config_version: string | null
    }>()
  })

  it('list every error code of the registry', () => {
    expectTypeOf<ApiError['code']>().toEqualTypeOf<
      | 'VALIDATION_FAILED'
      | 'ROUTE_NOT_FOUND'
      | 'WORKSPACE_UNKNOWN'
      | 'WORKSPACE_NOT_OPEN'
      | 'WORKSPACE_NOT_READY'
      | 'MIRROR_UNAVAILABLE'
      | 'MIRROR_NOT_UPDATED' // S0205 (BL-0215): the focus check's ledger changed and its copy could not follow
      | 'ENGINE_QUEUE_FULL'
      | 'JOB_CANCELLED'
      | 'ENGINE_STOPPED'
      | 'ENGINE_UNAVAILABLE'
      | 'CHANGE_OUTCOME_UNKNOWN'
      | 'LEDGER_EXTERNALLY_CHANGED'
      | 'LEDGER_CHANGING'
      | 'WRITES_PAUSED'
      | 'CHANGE_NOT_SAVED'
      | 'ACK_REQUIRED'
      | 'ACCOUNT_UNKNOWN' // S0236 (INV-15): a propose naming an account the ledger does not declare
      | 'EDIT_SENT_TO_ADD' // S0333: an add that names an existing transaction (the wrong tool)
      | 'PAD_NOT_OFFERED' // S2000 (BL-0645): a pad asked on an account that holds or allows a security
      | 'EARLIER_PAD_FILLS_SECURITY' // S2000 round 3: an earlier, still active pad would fill the check with a security
      | 'PAD_AMBIGUOUS' // S2006 fix round 2: another pad of the account has the same date and source
      | 'PAD_FILLS_UNKNOWN' // S1070: what a pad fills is not told (a shared place, no check there, a reshaped padding)
      | 'CHECK_DOES_NOT_AGREE' // S2003 (ADR-0076 decision 5): an AI's balance check the ledger does not agree with
      | 'ACK_UNEXPECTED'
      | 'WRITE_REFUSED_UNINTENDED_CHANGE'
      | 'WRITE_REFUSED_CHECK_FAILED'
      | 'ENCRYPTED_FILE_NOT_EDITABLE'
      | 'LEDGER_FILE_TOO_LARGE'
      | 'CHANGE_TOO_LARGE' // S1060 (BL-1137): a change too large for one activity-list record, refused at its preview
      | 'UNDO_TOO_LARGE' // S1060 round 1: an undo too large for one activity-list record, refused at its preview
      | 'TRAIL_UNAVAILABLE' // S0238: the activity trail's record could not be written, nothing saved
      | 'CHANGE_NOT_FOUND' // S0238 round 1: no record of a change this session did not issue here
      | 'TRAIL_UNREADABLE' // S0240: the activity trail's folder could not be opened or listed
      | 'TRAIL_RECORD_UNREADABLE' // S0240 round 2: a change record could not be read, so nothing was saved
      | 'TRAIL_RECORDS_DAMAGED' // S0240 round 3: a damaged change record refuses the activity list
      | 'TRAIL_SET_ASIDE_FAILED' // S0240 round 3: the set-aside could not move every damaged record
      | 'CHANGE_NOT_APPLIED' // S0267: changes.propose_undo's refusals (shared-layer §3.3)
      | 'CHANGE_NOT_SETTLED'
      | 'CHANGE_RECORDED_BY_NEWER'
      | 'CHANGE_FOLLOWED_BY_NEWER' // S0300 (BL-0465)
      | 'CHANGE_IS_AN_UNDO'
      | 'CHANGE_ALREADY_UNDONE'
      | 'CHANGE_TOUCHED_LATER'
      | 'CHANGE_TOUCHED_LATER_UNDONE'
      | 'CHANGE_CHANGED_OUTSIDE'
      | 'UNDO_ORDER_UNKNOWN'
      | 'PLAN_EXPIRED'
      | 'PLAN_ALREADY_CONFIRMED'
      | 'PLAN_UNKNOWN'
      | 'PLAN_NOT_PROPOSED_BY_CALLER'
      | 'PREVIEW_STALE'
      | 'UNPROMOTED_MUTATOR_ON_REAL_LEDGER'
      | 'LEDGER_UNAVAILABLE'
      | 'WS_CONFIG_INVALID'
      | 'NEWER_WORKSPACE'
      | 'RECOVERY_BLOCKED'
      | 'APP_CONFIG_INVALID'
      | 'NEWER_APP_STATE'
      | 'APP_CONFIG_UNREADABLE'
      | 'WORKSPACE_NOT_OPENED'
      | 'OPEN_UNDER_WAY'
      | 'CURSOR_STALE' // S0228: the operations kernel's paging (shared-layer §5)
      | 'CURSOR_MISMATCH'
      | 'QUERY_REFUSED' // S0228: query.sql's refusals (ADR-0016)
      | 'OPERATION_UNKNOWN' // S0230: a name no operation has, or one not offered to the caller
      | 'SESSION_UNKNOWN' // S0307: Import's sessions (A-import B.2)
      | 'SESSION_HELD'
      | 'SESSION_UNREADABLE'
      | 'REQUEST_ID_REUSED' // S0307 fix round 3 (RT2-3): a stage's request id sent again with another request
      | 'FILE_UNREADABLE' // S1500: the read-by-path port's one code (shared-layer §4.3)
      | 'IMPORT_SESSIONS_FULL' // S1500: Import's parse_file (A-import B.2)
      | 'IMPORT_TOO_LARGE' // S1510 fix round 2: an import's 64 MiB (A-import B.2)
      | 'ANCHOR_NEEDED'
      | 'ANCHOR_WRONG_KIND'
      | 'ANCHOR_NOT_OPEN'
      | 'ANCHOR_WRONG_CURRENCY'
      | 'CURRENCY_NEEDED' // S1509 (BL-1500): Import's CSV, XLS and XLSX by rule
      | 'CURRENCY_UNKNOWN' // S1520: import.parse_file and import.stage_rows (A-import B.2)
      | 'RULE_NONE_FITS'
      | 'RULE_SEVERAL_FIT'
      | 'RULE_UNKNOWN'
      | 'RULE_INVALID'
      | 'COLUMNS_NOT_CONFIRMED'
      | 'RULE_TRY_REPLACED' // S1537: import.rules.try
      | 'RULE_TRY_CHANGED'
      | 'SOURCE_UNKNOWN' // S1500 fix round 1 (V-7): import.drafts.list's source id
      | 'DRAFT_UNKNOWN' // S1012: the Transactions drafts (A-transactions B.2.2)
      | 'SESSION_STALE' // S1516: import.drafts.update (A-import B.2)
      | 'IMPORT_LINE_UNKNOWN'
      | 'SEVERAL_CATEGORIES'
      | 'DRAFT_FIELD_READ_ONLY' // S1526: import.drafts.update (A-import B.2)
      | 'SIGN_CONTRADICTS_BALANCE' // S1518: import.stage_rows (A-import B.2)
      | 'SOURCE_COMPLETE'
      | 'DRAFT_STALE'
      | 'DRAFTS_FULL'
      | 'DRAFT_UNREADABLE'
      | 'DRAFT_NEWER'
      | 'DRAFT_TOO_LARGE'
      | 'DRAFT_HELD' // S1013 (A-transactions TS6): a save of the draft's plan may still land
      | 'DRAFT_SAVED' // S1013 round 1: the draft's last save landed
      | 'DRAFT_UNSETTLED' // S1013 round 2: this run cannot tell whether the draft's save landed
      | 'DRAFT_PROPOSED' // S1013 round 2: a proposed draft takes no stage
      | 'TARGET_CHANGED'
      | 'TARGET_AMBIGUOUS'
      | 'TARGET_NOT_EDITABLE'
      | 'TRANSACTION_NOT_READ'
      | 'IDENTITY_KEY'
      | 'NOTHING_TO_CHANGE'
      | 'SWITCH_BROKEN'
      | 'CONFIRMATION_CHANGED'
      | 'CALLER_NOT_ALLOWED'
      | 'AGENT_ACCESS_OFF' // S0232: the agents' caller policy (shared-layer §4.2)
      | 'AGENT_NO_KEY' // S0331: an AI app's call with no key the list admits
      | 'AGENT_READ_ONLY' // S1008: a "Read only" key's call of a tool that is not a query
      | 'AGENT_CHANGE_LIMIT' // S1008: an AI app's change past its changes per hour
      | 'AGENT_SWITCH_NOT_SAVED' // S0248: the "Allow AI agents" switch could not be saved; agents are off
      | 'AGENT_KEYS_UNAVAILABLE' // S0323: the AI app keys' list is damaged, newer, unreadable or shared
      | 'AGENT_KEYS_FULL'
      | 'AGENT_KEY_NAME_TAKEN'
      | 'AGENT_KEY_UNKNOWN'
      | 'AGENT_KEY_REVOKED'
      | 'AGENT_KEY_NOT_REVOKED'
      | 'AGENT_KEYS_NOT_SAVED'
      | 'AGENT_KEY_BLOCKED' // S0323: a key's change could not be saved; the key is blocked until a restart
      | 'AGENT_KEY_REVOKE_NOT_SAVED' // S0323 round 1: the same for a revoke, in a revoke's words
      | 'SIGN_INS_UNAVAILABLE' // S1506 (EM0): the workspace's passwords file cannot be used
      | 'SIGN_IN_NOT_SAVED' // S1506: a write of it failed
      | 'SIGN_INS_FULL' // S1506 round 1 (F-3): past the file's bound
      | 'AI_NOT_SET_UP' // S1508 (AI0a2): the AI provider's settings and calls
      | 'AI_FAILED'
      | 'PROVIDER_URL_INSECURE'
      | 'HEADER_NAME_INVALID'
      | 'AI_HEADERS_FULL'
      | 'AI_ADDRESS_QUESTION'
      | 'AI_SETTINGS_UNAVAILABLE'
      | 'AI_SETTINGS_NOT_SAVED'
      | 'AI_KEYS_UNAVAILABLE'
      | 'AI_KEY_NOT_SAVED'
      | 'AI_KEY_NOT_MOVED'
      | 'SETTINGS_CHANGED' // S1508 round 1 (T28)
      | 'BUSY' // S0232: the agents' calls in flight are bounded
      | 'REQUEST_TOO_LARGE'
      | 'RECIPE_TOO_LARGE' // S2500: dashboards.validate's refusals of a recipe as a whole
      | 'FORMAT_NEWER'
      | 'CATALOG_SECTION_UNKNOWN' // S2502: dashboards.catalog's unknown section or entry
      | 'CATALOG_ENTRY_UNKNOWN'
      | 'DASHBOARD_UNKNOWN' // S2505: the dashboards store's reads
      | 'NOT_SHIPPED'
      | 'TOO_MANY_DASHBOARDS'
      | 'TOO_MANY_THEMES' // S2513: dashboard_themes.list
      | 'RECIPE_INVALID' // S2514: dashboards.run
      | 'WIDGET_UNKNOWN'
      | 'ANSWER_TOO_LARGE' // S2520: an AI app's dashboards.run
      | 'RUN_BUSY'
      | 'INTERNAL'
    >()
  })

  it('[S0173] type the boot answer: its phases, and a workspace problem told apart by its code', () => {
    type Boot = paths['/api/boot']['get']['responses'][200]['content']['application/json']['data']
    expectTypeOf<Boot['app']['phase']>().toEqualTypeOf<
      'RECOVERING' | 'APP_CONFIG_INVALID' | 'NEWER_APP_STATE' | 'APP_CONFIG_UNREADABLE' | 'NO_WORKSPACE' | 'APP_READY'
    >()
    type Workspace = NonNullable<Boot['workspace']>
    expectTypeOf<Workspace['phase']>().toEqualTypeOf<
      | 'OPENING'
      | 'READY' // no WARMING since S0205 (ADR-0015 amendment)
      | 'NOT_OPENED'
      | 'LEDGER_UNAVAILABLE'
      | 'WS_CONFIG_INVALID'
      | 'NEWER_WORKSPACE'
      | 'RECOVERY_BLOCKED'
    >()
    type Problem = NonNullable<Workspace['problem']>
    expectTypeOf<Extract<Problem, { code: 'LEDGER_UNAVAILABLE' }>['details']['reason']>().toEqualTypeOf<
      | 'folder_missing'
      | 'not_a_folder'
      | 'not_a_workspace'
      | 'ledger_missing'
      | 'ledger_not_a_file'
      | 'ledger_elsewhere'
      | 'unreadable'
    >()
    expectTypeOf<NonNullable<Boot['engine']>['code']>().toEqualTypeOf<'ENGINE_UNAVAILABLE'>()
    // S0184: the open's refusal, and the notices
    expectTypeOf<Extract<Problem, { code: 'WORKSPACE_NOT_OPENED' }>['details']['reason']>().toEqualTypeOf<
      | 'encrypted'
      | 'number_failed'
      | 'beancount_failed'
      | 'cache_on_share'
      | 'cloud_unavailable'
      | 'not_recorded'
      | 'app_folder' // S0184 round 1 (RT-F6)
      | 'not_prepared' // S0205 (W1): the open's mirror could not be published
    >()
    expectTypeOf<Boot['notices'][number]>().toEqualTypeOf<{ key: 'recovery.undone'; text: string }>()
  })

  it("[S0183] type the app's own problem: a refused workspace registry, told apart by its code", () => {
    type Boot = paths['/api/boot']['get']['responses'][200]['content']['application/json']['data']
    type AppProblem = NonNullable<Boot['app']['problem']>
    expectTypeOf<AppProblem['code']>().toEqualTypeOf<
      'APP_CONFIG_INVALID' | 'NEWER_APP_STATE' | 'APP_CONFIG_UNREADABLE'
    >()
    expectTypeOf<Extract<AppProblem, { code: 'NEWER_APP_STATE' }>['details']>().toEqualTypeOf<{
      format: number
      min_reader: number
      path: string
    }>()
    expectTypeOf<Extract<AppProblem, { code: 'APP_CONFIG_UNREADABLE' }>['details']>().toEqualTypeOf<{
      path: string
      errno: number | null
    }>()
    expectTypeOf<Extract<AppProblem, { code: 'APP_CONFIG_INVALID' }>['details']['reason']>().toEqualTypeOf<
      | 'not-utf8'
      | 'not-json'
      | 'duplicate-key'
      | 'not-an-object'
      | 'invalid'
      | 'duplicate-workspace'
      | 'too-large'
      | 'not-a-file'
      | 'unknown_fields'
    >()
  })

  it('type each code with its own details', () => {
    expectTypeOf<Extract<ApiError, { code: 'WORKSPACE_NOT_OPEN' }>['details']>().toEqualTypeOf<{
      open_workspace: string | null
      switching: boolean
    }>()
    expectTypeOf<Extract<ApiError, { code: 'WORKSPACE_NOT_READY' }>['details']>().toEqualTypeOf<{
      phase: 'WARMING'
    }>()
    // S0205 (BL-0215): the focus check could not update the app's copy of a changed ledger
    expectTypeOf<Extract<ApiError, { code: 'MIRROR_NOT_UPDATED' }>['details']>().toEqualTypeOf<{
      reason: 'number_failed' | 'beancount_failed' | 'cache_on_share' | 'cloud_unavailable' | 'not_prepared'
      path: string | null
      line: number | null
    }>()
    // S0117: the write contract's codes (BL-0106)
    expectTypeOf<Extract<ApiError, { code: 'ACK_REQUIRED' }>['details']>().toEqualTypeOf<{
      error_keys: string[]
    }>()
    expectTypeOf<Extract<ApiError, { code: 'WRITE_REFUSED_CHECK_FAILED' }>['details']>().toEqualTypeOf<{
      step: 'plan' | 'apply' | 'parse' | 'diff' | 'spans' | 'load' | 'errors' | 'files'
    }>()
    expectTypeOf<Extract<ApiError, { code: 'ENCRYPTED_FILE_NOT_EDITABLE' }>['details']>().toEqualTypeOf<{
      path: string | null
    }>()
    expectTypeOf<Extract<ApiError, { code: 'UNPROMOTED_MUTATOR_ON_REAL_LEDGER' }>['details']>().toEqualTypeOf<{
      mutator: string
    }>()
    expectTypeOf<Extract<ApiError, { code: 'PLAN_EXPIRED' }>['details']>().toEqualTypeOf<null>()
    // S0058: the engine-job codes (engine-jobs §11)
    expectTypeOf<Extract<ApiError, { code: 'JOB_CANCELLED' }>['details']>().toEqualTypeOf<{
      cannot_stop_ahead: boolean
    }>()
    expectTypeOf<Extract<ApiError, { code: 'ENGINE_STOPPED' }>['details']>().toEqualTypeOf<{
      reason: 'crashed' | 'killed_by_system'
    }>()
    expectTypeOf<Extract<ApiError, { code: 'ENGINE_UNAVAILABLE' }>['details']>().toEqualTypeOf<{
      reason: 'stopped_often' | 'incompatible' | 'cannot_start' | 'closing' | 'app_folder_missing' // S0102
    }>()
    expectTypeOf<Extract<ApiError, { code: 'WORKSPACE_UNKNOWN' }>['details']>().toEqualTypeOf<null>()
  })

  it('give each code its class', () => {
    expectTypeOf<Extract<ApiError, { code: 'WORKSPACE_NOT_OPEN' }>['class']>().toEqualTypeOf<'conflict'>()
    expectTypeOf<Extract<ApiError, { code: 'INTERNAL' }>['class']>().toEqualTypeOf<'internal'>()
  })

  it('give a validation error its located issues', () => {
    expectTypeOf<Extract<ApiError, { code: 'VALIDATION_FAILED' }>['issues']>().toEqualTypeOf<
      { path: string; message: string }[]
    >()
  })
})
