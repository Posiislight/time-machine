// Screen 12: demonstration entry point.
import { h, s } from '../dom.js';
import { icon } from '../icons.js';
import { get, post, appState } from '../api.js';
import { setTop } from '../shell.js';
import { chip, pill, button, reversibility, modal, notConnected } from '../components.js';
import { go } from '../router.js';
import { timelineNode } from '../components.js';
import { taskTarget } from '../task_target.js';

const LANE_Y = [40, 18];

/** Small illustration of a scenario: kind per node, lane 0 is the main line, lane 1 a branch that forks from it. */
export function miniTimeline(points) {
  const svg = s('svg', { viewBox: '0 0 332 64', preserveAspectRatio: 'xMidYMid meet', role: 'img', 'aria-label': 'Scenario timeline' });
  const x = i => 40 + i * 75;
  svg.appendChild(s('path', { d: 'M 16 40 L 316 40', stroke: 'var(--info)', 'stroke-width': 2, fill: 'none' }));
  const fork = points.findIndex(p => p.lane === 1);
  if (fork > 0) {
    const fx = x(fork - 1);
    svg.appendChild(s('path', { d: `M ${fx} 40 C ${fx + 20} 40 ${fx + 20} 18 ${fx + 40} 18 L 316 18`, stroke: 'var(--tx-2)', 'stroke-width': 2, fill: 'none' }));
  }
  points.forEach((p, i) => {
    const g = s('g', { transform: `translate(${x(i)} ${LANE_Y[p.lane] || 40})` });
    const kind = { checkpoint: 'checkpoint', action: 'action', failed: 'failed', irreversible: 'irreversible' }[p.kind] || 'action';
    g.appendChild(timelineNode(kind === 'failed' ? 'dot-bad' : kind, 0, 0));
    svg.appendChild(g);
  });
  return svg;
}

function card(n, scenario, onPlay) {
  const play = button('Play scenario', { kind: 'primary', icon: 'play', onClick: () => onPlay(scenario, play) });
  return h('article', { class: 'card' },
    h('div', { class: 'card-head' }, h('div', { class: 'card-title' }, h('span', { class: 'card-num' }, String(n)), scenario.title), chip('Simulated', 'warn', 'film')),
    h('p', null, scenario.subtitle),
    h('div', { class: 'mini' }, miniTimeline(scenario.timeline)),
    h('ul', null, scenario.steps.map(step => h('li', null, icon('chevron-right', 12), h('span', null, step)))),
    h('div', { class: 'card-foot' }, h('div', { class: 'l' }, reversibility(scenario.reversibility.toLowerCase()), h('span', null, '~' + scenario.minutes + ' min')), play));
}

function demoNav() {
  const item = (name, label, on, href) => h('a', { class: ['nav-item', on && 'active'], href }, icon(name, 14, on ? '#fff' : null), h('span', { class: 'nav-label' }, label));
  return h('nav', { class: 'left-nav', 'aria-label': 'Sessions' },
    item('layers', 'All sessions', false, '#/sessions'), item('circle-play', 'New session', true, '#/demo'), item('archive', 'Archived', false, '#/sessions?filter=archived'),
    h('div', { class: 'nav-spacer' }),
    h('div', { class: 'note-card' }, h('div', { class: 't' }, icon('film', 13, 'var(--warn)'), 'Simulated'),
      h('p', null, 'The scripted scenarios are not recordings of a real agent. No website, computer or account is touched, and every check is simulated.')));
}

/** Ready-made tasks on other websites: none of these needs the connected shop. */
const WEB_EXAMPLES = [
  ['Maritime pricing', 'Go to maritime.sh and find out how much it costs and how to get started.'],
  ['Weekend weather', "Search Google for this weekend's weather in Lagos and tell me what it says."],
  ['A to-do list', 'Open https://todomvc.com/examples/react/dist, add three todos (buy milk, book a dentist, water the plants), then tick the first one.'],
];

/** Ready-made tasks for the connected shop, worded like tasks the agent has already completed on it. */
const EXAMPLES = [
  ['Change one price', shop => `Open ${shop} and change one price: Burr Grinder to 128.00, then save. Change nothing else.`],
  ['Discount three products (one price is wrong)', shop => `Open ${shop} and change three product prices: Pour-over Kettle to 71.10, Burr Grinder to 116.10, Espresso Machine to 31.41. `
    + 'The list shows them in that order: click the first one, Pour-over Kettle. For each product: triple-click the number in its Price box and give the new number as the text of that same triple_click action '
    + '(it selects the number and types over it in one step). An "Unsaved changes" bar then appears at the top of the page: click its Save button, and wait until it is saved. '
    + 'Then click the down arrow at the top right of the page to go to the next product. Change nothing else.'],
];

function customTask(configured, shop) {
  const input = h('input', { type: 'text', placeholder: shop ? 'Describe any task, e.g. “make the burr grinder 5 dollars cheaper” or “find this weekend’s weather in Lagos”' : 'Describe any task, on any website', 'aria-label': 'Task for a live agent', disabled: !configured });
  const error = h('span', { class: 'inline-error' });
  let starting = false;   // a double click must never create a second computer and session
  const start = button('Start live task', { kind: 'primary', icon: 'play', disabled: !configured, onClick: () => {
    if (starting) return;
    const task = input.value.trim();
    if (!task) { error.textContent = 'Describe the task first.'; return; }
    error.textContent = '';
    const target = taskTarget(task, shop), onShop = !!shop && target === shop;
    let dialog = null;
    const confirm = { label: 'Start live task', kind: 'primary', onClick: async () => {
        if (starting) return false;
        starting = true;
        start.disabled = true;
        dialog.setActions([{ label: 'Cancel', disabled: true }, { label: 'Starting…', kind: 'primary', disabled: true }]);
        try {
          const computer = await post('/api/live/create', { user: 'time-machine-' + Date.now().toString(36), os: 'linux', reuse: true, task: target || task });
          const id = computer.id || computer.computerId || computer.computer_id;
          if (!id) throw new Error('Maritime returned no computer ID');
          const created = await post('/api/session/task', { title: task, computer: id, ...(target ? { target } : {}) });
          const notes = computer.reused && computer.note ? [computer.note] : [];
          try { await post('/api/ui/autorun/start', { session: created.id, task, max_steps: 45 }); }
          catch (e) { notes.push('The agent did not start: ' + e.message + ' The session is open; nothing has run on the computer.'); }
          try { if (notes.length) sessionStorage.setItem('tm-start-note-' + created.id, notes.join(' ')); } catch (_) { /* private mode */ }
          go('/s/' + created.id);
        } catch (e) { error.textContent = e.message; starting = false; start.disabled = !configured; }
    } };
    dialog = modal('Start a live task?', h('div', null,
      h('p', null, onShop ? 'The agent will work on the connected Shopify store. You can rewind product titles, prices and status afterwards. For another website, put its address in the task.'
        : (target ? 'The agent will start on ' + target + '.' : 'No website is named, so the agent browses freely: it can open any website.')
          + ' Time Machine shows every step. Only changes in the connected Shopify store can be rewound.'),
      h('p', null, 'It runs on a real Maritime computer and uses real credit. Steps that look risky stop and wait for your approval.')), [{ label: 'Cancel' }, confirm]);
  } });
  return h('section', { class: 'custom' },
    h('div', { class: 'custom-head' }, h('div', { class: 't' }, icon('zap', 15, 'var(--ok)'), 'Start a live agent task'), chip('Live · uses real credit', 'ok', 'radio')),
    h('p', null, shop ? 'A real agent works on a Maritime computer, on any website. You can rewind what it changes in the connected Shopify store (product titles, prices and status). On other websites you see the history, but cannot undo it.'
      : 'A real agent works on a Maritime computer, on any website. No Shopify store is connected, so you may see the history but not be able to undo changes.'),
    configured ? h('div', { class: 'custom-row' }, h('label', { class: 'prompt' }, icon('sparkles', 14), input), start)
      : h('div', { class: 'custom-row', style: 'border:1px solid var(--line);border-radius:8px' }, notConnected('Add a Maritime key in Settings')),
    configured ? h('div', { class: 'examples' }, h('span', null, 'Try one:'),
      [...(shop ? EXAMPLES.map(([label, text]) => [label, text(shop)]) : []), ...WEB_EXAMPLES]
        .map(([label, text]) => button(label, { size: 'sm', onClick: () => { input.value = text; error.textContent = ''; input.focus(); } }))) : null,
    error,
    h('div', { class: 'notes' }, h('span', null, icon('shield-check', 12), 'Runs on Maritime, not on your computer'), h('span', null, icon('lock', 12), 'Risky-looking steps wait for your approval')));
}

export async function demoScreen() {
  setTop({ title: 'New session', status: 'idle' });
  const [data, app] = await Promise.all([get('/api/ui/demo/scenarios'), appState()]);
  const error = h('p', { class: 'inline-error' });
  const onPlay = async (scenario, button) => {
    button.disabled = true;
    error.textContent = '';
    try { const { id } = await post('/api/ui/demo/play', { id: scenario.id }); go('/s/' + id); }
    catch (e) { error.textContent = e.message; button.disabled = false; }
  };
  return h('div', { class: 'screen' }, demoNav(),
    h('div', { class: 'demo-page' },
      h('div', null, h('h1', null, 'New session'),
        h('p', { class: 'lede' }, 'Give a real agent a task, watch each step it takes, then rewind what it changed.')),
      customTask(!!app.maritimeConfigured, app.shop),
      h('div', null, h('h2', { class: 'demo-h2' }, 'Or try a scripted scenario'),
        h('p', { class: 'lede' }, 'These are hand-written scripts, not a real agent. No website is contacted and every check is simulated.')),
      h('section', { class: 'custom' },
        h('div', { class: 'custom-head' }, h('div', { class: 't' }, icon('store', 15, 'var(--ok)'), 'Flash-sale lab: five apps, one rewind'), chip('Simulated', 'warn', 'film')),
        h('p', null, 'An agent wrecks a sale across five connected commerce apps. Rewind it, keep the warehouse change a person made, and run it correctly.'),
        h('a', { class: 'btn btn-md btn-secondary', style: { alignSelf: 'flex-start' }, href: '#/lab', 'data-testid': 'open-lab' }, 'Open the flash-sale lab')),
      h('div', { class: 'cards' }, data.scenarios.map((sc, i) => card(i + 1, sc, onPlay))), error,
      h('div', { class: 'legend-row' },
        h('span', null, chip('Simulated', 'warn', 'film'), 'scripted, nothing real changes, checks are simulated'), h('span', null, chip('Live', 'ok', 'radio'), 'real Maritime computer, real side effects, real read-back'))));
}
