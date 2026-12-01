// Route entry for the Flash Sale Lab.
import { h } from '../dom.js';
import { api } from './core.js';
import { frame, VIEWS } from './frame.js';
import { objectiveView, agentView, opsView } from './overview_views.js';
import { appView } from './apps.js';
import { historyView } from './history.js';
import { rewindView } from './rewind.js';
import { branchView, compareView } from './branch.js';

const BUILDERS = {
  objective: objectiveView, agent: agentView, ops: opsView, history: historyView, rewind: rewindView, branch: branchView, compare: compareView,
  storefront: appView('storefront'), inventory: appView('inventory'), fulfilment: appView('fulfilment'), marketing: appView('marketing'), procurement: appView('procurement'),
};

export async function labScreen({ params, query }) {
  const view = VIEWS.includes(params.view) ? params.view : 'objective';
  const ov = await api('overview');
  const body = await BUILDERS[view]({ ov, query });
  return frame(ov, view, body);
}
