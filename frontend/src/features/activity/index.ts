// The Activity feature (S0252; S-U2 B.4 `features/activity/`): the page the shell routes to at `/w/:ws/activity`, and
// (S0257) the band's and the bell's reads the shell draws (`app/shell/ActivityAlerts.vue`); (S0263) a change's page at
// `/w/:ws/activity/:changeId` and its route.
export { default as ActivityPage } from './ActivityPage.vue'
export { default as ChangeDetailPage } from './ChangeDetailPage.vue'
export { CHANGE_ROUTE, changeRoute } from './changeRoute'
export { REVIEW_QUERY, useActivityAlerts } from './useActivityAlerts'
