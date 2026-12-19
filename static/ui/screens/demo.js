// Screen 12: demonstration entry point.
import { h, s } from '../dom.js';
import { icon } from '../icons.js';
import { get, post, appState } from '../api.js';
import { setTop } from '../shell.js';
import { chip, pill, button, reversibility, modal, notConnected } from '../components.js';
import { go } from '../router.js';
import { timelineNode } from '../components.js';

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
    item('layers', 'All sessions', false, '#/sessions'), item('circle-play', 'Demonstration mode', true, '#/demo'), item('archive', 'Archived', false, '#/sessions?filter=archived'),
    h('div', { class: 'nav-spacer' }),
    h('div', { class: 'note-card' }, h('div', { class: 't' }, icon('film', 13, 'var(--warn)'), 'Simulated'),
      h('p', null, 'Scenarios are scripted, not recordings of a real agent. No website, computer or account is touched, and every check is simulated.')));
}

function customTask(configured) {
  const input = h('input', { type: 'text', placeholder: 'Describe what the agent should do — e.g. “add three monitors to a cart on northwind-supply.com”', 'aria-label': 'Task for a live agent', disabled: !configured });
  const error = h('span', { class: 'inline-error' });
  let starting = false;   // a double click must never create a second computer and session
  const start = button('Start live task', { kind: 'primary', icon: 'play', disabled: !configured, onClick: () => {
    if (starting) return;
    const task = input.value.trim();
    if (!task) { error.textContent = 'Describe the task first.'; return; }
    error.textContent = '';
    let dialog = null;
    const confirm = { label: 'Start live task', kind: 'primary', onClick: async () => {
        if (starting) return false;
        starting = true;
        start.disabled = true;
        dialog.setActions([{ label: 'Cancel', disabled: true }, { label: 'Starting…', kind: 'primary', disabled: true }]);
        try {
          const computer = await post('/api/live/create', { user: 'time-machine-' + Date.now().toString(36), os: 'linux', reuse: true, task });
          const id = computer.id || computer.computerId || computer.computer_id;
          if (!id) throw new Error('Maritime returned no computer ID');
          const created = await post('/api/session/task', { title: task, computer: id });
          const notes = computer.reused && computer.note ? [computer.note] : [];
          try { await post('/api/ui/autorun/start', { session: created.id, task }); }
          catch (e) { notes.push('The agent did not start: ' + e.message + ' The session is open; nothing has run on the computer.'); }
          try { if (notes.length) sessionStorage.setItem('tm-start-note-' + created.id, notes.join(' ')); } catch (_) { /* private mode */ }
          go('/s/' + created.id);
        } catch (e) { error.textContent = e.message; starting = false; start.disabled = !configured; }
    } };
    dialog = modal('Start a live task?', h('p', null, 'This starts a Maritime computer and uses real credit. The agent then works on the task by itself. Time Machine records every action; changes to apps it has a probe for (the Northwind store and your Shopify store) can be undone and read back. Steps that look risky stop and wait for your approval.'), [{ label: 'Cancel' }, confirm]);
  } });
  return h('section', { class: 'custom' },
    h('div', { class: 'custom-head' }, h('div', { class: 't' }, icon('zap', 15, 'var(--ok)'), 'Start a custom agent task'), chip('Live · uses real credit', 'ok', 'radio')),
    h('p', null, 'Runs on a Maritime machine with a fresh browser. Time Machine records every action so you can rewind it.'),
    configured ? h('div', { class: 'custom-row' }, h('label', { class: 'prompt' }, icon('sparkles', 14), input), start)
      : h('div', { class: 'custom-row', style: 'border:1px solid var(--line);border-radius:8px' }, notConnected('Add a Maritime key in Settings')),
    error,
    h('div', { class: 'notes' }, h('span', null, icon('shield-check', 12), 'Sandboxed browser'), h('span', null, icon('lock', 12), 'Risky-looking steps wait for your approval')));
}

export async function demoScreen() {
  setTop({ title: 'Demonstration mode', status: 'idle', statusPill: pill('Simulated scenarios', 'warn')});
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
      h('div', null, h('h1', null, 'Try Time Machine on a scripted scenario'),
        h('p', { class: 'lede' }, 'Each scenario is a hand-written script of what an agent might do, played through the same recovery screens. It is not a recording of a real agent: no website is contacted and every check is simulated. To see real evidence, start a live task below or open a real session.')),
      h('section', { class: 'custom' },
        h('div', { class: 'custom-head' }, h('div', { class: 't' }, icon('store', 15, 'var(--ok)'), 'Flash-sale lab: five apps, one rewind'), chip('Main demo · simulated', 'warn', 'film')),
        h('p', null, 'An agent wrecks a sale across five connected commerce apps. Rewind it, keep the warehouse change a person made, and run it correctly.'),
        h('a', { class: 'btn btn-md btn-primary', href: '#/lab', 'data-testid': 'open-lab' }, 'Open the flash-sale lab')),
      h('div', { class: 'cards' }, data.scenarios.map((sc, i) => card(i + 1, sc, onPlay))), error,
      customTask(!!app.maritimeConfigured),
      h('div', { class: 'legend-row' },
        h('span', null, chip('Simulated', 'warn', 'film'), 'scripted, nothing real changes, checks are simulated'), h('span', null, chip('Live', 'ok', 'radio'), 'real Maritime computer, real side effects, real read-back'))));
}
