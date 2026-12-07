// The Activity feature (S0252; S-U2 B.4 `features/activity/`): the page the shell routes to at `/w/:ws/activity`, and
// (S0257) the band's and the bell's reads the shell draws (`app/shell/ActivityAlerts.vue`).
export { default as ActivityPage } from './ActivityPage.vue'
export { REVIEW_QUERY, useActivityAlerts } from './useActivityAlerts'
