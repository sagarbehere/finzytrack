// A change's page route (S0263, S-U2 U2-6): since S0264 it lives with ChangeView (`components/app/change/changeLink.ts`),
// so ProposalReview links to a change without a cross-feature edge; Activity's index exports it from here as before.
export { CHANGE_ROUTE, changeRoute } from '../../components/app/change/changeLink'
