// The contract's schemas the rest of the app names (ADR-0038): only src/api reads api/generated (INV-12's layer map).
import type { components, operations } from './generated/openapi'

type Schemas = components['schemas']

/** The answer of `GET /api/boot` (S0173): the app's phase, the workspace the boot was asked to open, an engine problem. */
export type BootData = Schemas['BootData']
/** The answer of `GET /api/switch` and of the switch's presses (S0188, S0191). */
export type SwitchData = Schemas['SwitchData']
/** A notice the open of a workspace asks the band to show: saves on its drive are best effort (S0212, BL-0166). */
export type DriveNotice = Schemas['DriveNotice']
/** A problem of the workspace a boot or a switch could not open; the blocked screen's (S0191). */
export type WorkspaceProblem = NonNullable<Schemas['BootWorkspace']['problem']>
export type BlockedProblem = Schemas['RecoveryBlockedProblem']
/** The body of `POST /api/workspaces/{key}/open`: Retry, or a blocked screen's offer by its id (S0191). */
export type OpenRequest = Schemas['OpenRequest']
/** The answer of `GET /api/workspaces`: the registered workspaces with their status, or the app's problem (S0196). */
export type WorkspacesData = Schemas['WorkspacesData']
/** The answer of `GET /api/app/quiesce` and of the quit's presses (S0189). */
export type QuitData = Schemas['QuitData']
/** The body of `POST /api/app/quiesce/anyway`: the facts of the confirmation the user confirmed. */
export type QuitConfirmed = Schemas['QuitConfirmed']
/** The answer of `GET /api/w/{ws}/ops/ledger.errors`: the first errors of the load and how many there are (S0204). */
export type LedgerErrorsData = Schemas['LedgerErrorsData']
export type LedgerErrorItem = Schemas['LedgerErrorItem']
/** One declared account as `accounts.list` gives it (S0231, SQ1): its name (ledger text), canonical kind or null, open
 * and close dates (S0241: the accounts catalog, `catalog/accounts.ts`). */
export type AccountItem = Schemas['AccountItem']
/** One account's figure of `accounts.balances` (S0324), its closed accounts' list included (S0329). */
export type AccountBalance = Schemas['AccountBalance']
/** One account of `reconcile.status` (S0328, S0334): its reconciliation marker's state and, per commodity, what its
 * detail says (S0337: the Accounts page's marker). */
export type AccountMark = Schemas['AccountMark']
export type CommodityMark = Schemas['CommodityMark']
/** One account in detail as `accounts.get` gives it (S0325), and the metadata vocabulary of `metadata.vocabulary`
 * (S0327): the Accounts page's details panel reads both (S2007). */
export type AccountDetails = Schemas['AccountDetails']
export type Vocabulary = Schemas['Vocabulary']
/** The answer of `agents.get` and of `agents.allow`: "Allow AI agents" and Claude Desktop's config (S0248; S1038). */
export type AgentsData = Schemas['AgentsData']
/** The body of `agents.keys.create` and its answer: a new AI app key, told once (S0323, BL-0518; S1038). */
export type NewAgentKey = Schemas['NewAgentKey']
export type CreatedAgentKey = Schemas['CreatedAgentKey']
/** A row of `GET /api/w/{ws}/ops/changes.list` (S0240, S0251; S0252: the Activity page): a change, or an outside row. */
export type ActivityRow = Schemas['ActivityRow']
/** A page of `changes.list` (S1015: the band reads one, and counts by its `total_changes`). */
export type ActivityPageAnswer = Schemas['ActivityPage']
/** `changes.list`'s query and `changes.mark_reviewed`'s body (S1015, C-5: Mark all's filters are their shared fields). */
export type ChangesListQuery = NonNullable<operations['changes_list']['parameters']['query']>
export type MarkReviewedBody = Schemas['MarkReviewed']
export type ListedChange = Schemas['ListedChange']
export type ChangeParty = Schemas['Party']
export type OutsideChange = Schemas['OutsideChange']
/** A reconciled balance a change breaks, as its record holds it (`changes.get`; S0257: the band's line). */
export type RecordedBreak = Schemas['RecordedBreak']
/** `changes.get`'s answer (S0238, S0256; S0263: a change's page and ChangeView). */
export type ChangeAnswer = Schemas['ChangeAnswer']
/** The answer of `changes.mark_reviewed` (S0254; S0257: the mark's outcome). */
export type MarkedReviewed = Schemas['MarkedReviewed']
/** A propose operation's answer: the kept plan, its diff, net effect, entries and new errors (shared-layer §2.4 item 3;
 * S0264: the window save's `useProposal` and ProposalReview). */
export type Proposal = Schemas['Proposal']
/** The answer of `changes.apply`: the change's id, its status and its link (S0238, S0253; S0264). */
export type Applied = Schemas['Applied']
/** The answer of `changes.propose_undo`: a kept plan and the change it undoes (S0267; S0280: Undo in the window). */
export type UndoProposal = Schemas['UndoProposal']
/** Why Undo is not offered for a change (`undo_refused`, S0261's undone rule; S0280: the disabled Undo's reason). */
export type UndoRefused = Schemas['Refused']
/** One transaction of `transactions.list` with all its postings (S0231; S1045: the Transactions page), and one of its
 * postings. */
export type TransactionItem = Schemas['TransactionBlock']
export type TransactionPosting = Schemas['PostingItem']
/** The list's filters as a JSON body (S1067: `transactions.of_targets`). */
export type TransactionFilters = Schemas['TransactionFilters']
/** A Transactions draft's step as the window stages it, and as `transactions.drafts.get` answers it (S1012, TS8; S1059:
 * the window's draft model, `features/transactions/draft/`). */
export type StepInput = Schemas['StepInput']
export type StepAnswer = Schemas['StepAnswer']
/** The kept draft's calls (S1012, S1066: `transactions.drafts.*`). */
export type DraftAnswer = Schemas['DraftAnswer']
export type StageDraft = Schemas['StageDraft']
export type Staged = Schemas['Staged']
export type SettleDraft = Schemas['SettleDraft']
export type DraftSettled = Schemas['DraftSettled']
export type DiscardDraft = Schemas['DiscardDraft']
export type DraftDiscarded = Schemas['DraftDiscarded']
/** A transaction as a step read it: `(id, content_hash)` locates it, `key_digest` is the entry read (R2-T1). */
export type HeldTarget = Schemas['HeldTarget']
export type TargetsScope = Schemas['TargetsScope']
export type AllScope = Schemas['AllScope']
export type StepAction = StepInput['action']
export type CostSpec = Schemas['CostSpec']
export type PostingSpec = Schemas['PostingSpec']
/** One dashboard of `dashboards.list`, or a file of the folder that is not shown (S2505; S2538: the dashboards page). */
export type DashboardItem = Schemas['ListItem']
/** The answer of `dashboards.run` (S2514; S2538), one card of it, and one located issue. */
export type DashboardRun = Schemas['RunOutput']
export type DashboardCard = Schemas['CardOut']
export type DashboardIssue = Schemas['RecipeIssue']
