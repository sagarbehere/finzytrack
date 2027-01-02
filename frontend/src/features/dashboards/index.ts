// The Dashboards feature (S2538; B-dashboards-boards.md): the page the shell routes to at `/w/:ws/dashboards`, and what
// the top bar's search needs to find a dashboard and open it.
export { default as DashboardsPage } from './DashboardsPage.vue'
export { openItems, titleOf, useDashboards } from './reads'
export { rememberedAddress } from './useTabs'
