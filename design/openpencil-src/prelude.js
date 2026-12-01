const V = defineVars('Color', {
  'bg/canvas': '#0a0a0a', 'bg/sidebar': '#0c0c0c', 'bg/panel': '#111111', 'bg/raised': '#171717', 'bg/hover': '#1c1c1c', 'bg/inset': '#060606',
  'border/default': '#262626', 'border/strong': '#333333', 'border/focus': '#ffffff',
  'text/body': '#d4d4d4', 'text/strong': '#ffffff', 'text/muted': '#8f8f8f', 'text/faint': '#5c5c5c', 'text/inverse': '#000000',
  'ok/fg': '#4ade80', 'ok/bg': '#0c1a12', 'ok/line': '#14532d',
  'warn/fg': '#fbbf24', 'warn/bg': '#17130a', 'warn/line': '#4a3b10',
  'bad/fg': '#f87171', 'bad/bg': '#1c0d0d', 'bad/line': '#7f1d1d',
  'info/fg': '#7dd3fc', 'info/bg': '#0b1920', 'info/line': '#1e3a4a',
  'branch/active': '#7dd3fc', 'branch/main': '#d4d4d4', 'branch/historical': '#4a4a4a',
  'site/bg': '#ffffff', 'site/text': '#111827', 'site/muted': '#6b7280', 'site/line': '#e5e7eb', 'site/accent': '#1f6f5c'
}, { mode: 'Dark' })
const SC = defineVars('Scale', {
  'radius/sm': 4, 'radius/md': 6, 'radius/lg': 8, 'radius/xl': 12,
  'space/1': 4, 'space/2': 8, 'space/3': 12, 'space/4': 16, 'space/5': 20, 'space/6': 24, 'space/8': 32
}, { mode: 'Default' })
const K = {
  bg: V['bg/canvas'], side: V['bg/sidebar'], panel: V['bg/panel'], raised: V['bg/raised'], hover: V['bg/hover'], inset: V['bg/inset'],
  line: V['border/default'], line2: V['border/strong'], focus: V['border/focus'],
  text: V['text/body'], strong: V['text/strong'], muted: V['text/muted'], faint: V['text/faint'], inv: V['text/inverse'],
  ok: V['ok/fg'], okBg: V['ok/bg'], okLine: V['ok/line'],
  warn: V['warn/fg'], warnBg: V['warn/bg'], warnLine: V['warn/line'],
  bad: V['bad/fg'], badBg: V['bad/bg'], badLine: V['bad/line'],
  info: V['info/fg'], infoBg: V['info/bg'], infoLine: V['info/line'],
  bA: V['branch/active'], bM: V['branch/main'], bH: V['branch/historical'],
  sBg: V['site/bg'], sText: V['site/text'], sMuted: V['site/muted'], sLine: V['site/line'], sAcc: V['site/accent']
}
const R = { sm: SC['radius/sm'], md: SC['radius/md'], lg: SC['radius/lg'], xl: SC['radius/xl'] }
const SP = { 1: SC['space/1'], 2: SC['space/2'], 3: SC['space/3'], 4: SC['space/4'], 5: SC['space/5'], 6: SC['space/6'], 8: SC['space/8'] }

const T = ({ s = 13, wt = 400, c = K.text, mono = false, children, ...p }) =>
  <Text font={mono ? 'Geist Mono' : 'Geist'} size={s} weight={wt} color={c} {...p}>{children}</Text>
const I = ({ n, s = 14, c = K.muted }) => <Icon name={'lucide:' + n} size={s} color={c} />
const Row = ({ children, ...p }) => <Frame flex="row" items="center" {...p}>{children}</Frame>
const Col = ({ children, ...p }) => <Frame flex="col" {...p}>{children}</Frame>
const Div = ({ v = false, c = K.line }) => v ? <Frame w={1} h="fill" bg={c} /> : <Frame h={1} w="fill" bg={c} />
const Eyebrow = ({ children, c = K.muted }) => <T s={11} wt={500} c={c} letterSpacing={0.8} textCase="upper">{children}</T>
const Kbd = ({ children }) => <Frame flex="row" px={5} py={1} rounded={R.sm} stroke={K.line2}><T mono s={10} c={K.muted}>{children}</T></Frame>

const TONES = {
  ok: [K.ok, K.okBg, K.okLine], warn: [K.warn, K.warnBg, K.warnLine], bad: [K.bad, K.badBg, K.badLine],
  info: [K.info, K.infoBg, K.infoLine], neutral: [K.muted, K.raised, K.line2], strong: [K.strong, K.hover, K.line2]
}
const txt = (ch) => [].concat(ch).flat().filter(x => x !== null && x !== undefined && x !== false).join('')
// Instances of the library components
const Btn = ({ k = 'Secondary', sz = 'Md', children }) => <Instance of="Button" Kind={k} Size={sz} Label={txt(children)} />
const Pill = ({ t = 'Neutral', children }) => <Instance of="Status" Tone={t} Label={txt(children)} />
const Node = ({ k = 'Action' }) => <Instance of="Timeline node" Kind={k} />
const Tab = ({ on = false, children }) => <Instance of="Tab" State={on ? 'Active' : 'Inactive'} Label={txt(children)} />

const IconBtn = ({ n, c = K.muted, s = 15, box = 28, outline = false, fill = null }) =>
  <Frame w={box} h={box} flex="row" justify="center" items="center" rounded={R.md} {...(outline ? { stroke: K.line2 } : {})} {...(fill ? { bg: fill } : {})}>
    <I n={n} s={s} c={c} />
  </Frame>
const IBtn = ({ n, k = 'secondary', children, c }) => {
  const prim = k === 'primary', danger = k === 'danger', ghost = k === 'ghost'
  return <Frame flex="row" items="center" gap={6} px={12} h={32} rounded={R.lg}
    {...(prim ? { bg: K.strong } : ghost ? {} : danger ? { stroke: K.badLine, bg: K.badBg } : { stroke: K.line2 })}>
    <I n={n} s={14} c={c || (prim ? K.inv : danger ? K.bad : K.text)} />
    <T s={13} wt={500} c={c || (prim ? K.inv : danger ? K.bad : K.text)}>{children}</T>
  </Frame>
}
const Chip = ({ t = 'neutral', n, children, mono = false }) => {
  const [fg, bgc, ln] = TONES[t]
  return <Frame flex="row" items="center" gap={4} px={6} h={18} rounded={R.sm} bg={bgc} stroke={ln}>
    {n ? <I n={n} s={11} c={fg} /> : null}
    <T s={11} wt={500} c={fg} mono={mono}>{children}</T>
  </Frame>
}
const REV = {
  rev: ['ok', 'rotate-ccw', 'Reversible'], cond: ['warn', 'triangle-alert', 'Conditional'],
  irr: ['bad', 'lock', 'Irreversible'], ro: ['neutral', 'eye', 'Read-only'], comp: ['warn', 'repeat', 'Compensable']
}
const Rev = ({ r = 'rev' }) => <Chip t={REV[r][0]} n={REV[r][1]}>{REV[r][2]}</Chip>
const Ckpt = ({ id }) => <Frame flex="row" items="center" gap={4} px={5} h={18} rounded={R.sm} stroke={K.infoLine} bg={K.infoBg}>
  <Frame w={7} h={7} rotate={45} stroke={K.info} strokeWidth={1.5} />
  <T mono s={10} wt={500} c={K.info}>{id}</T>
</Frame>
const STAT = {
  done: ['circle-check', K.muted], run: ['loader-circle', K.info], fail: ['circle-x', K.bad], queued: ['circle-dashed', K.faint],
  reverted: ['undo-2', K.faint], ok: ['circle-check', K.ok], warn: ['circle-alert', K.warn], blocked: ['octagon-pause', K.warn]
}

// ---------- Shell pieces ----------
const Brand = () => <Row gap={10}>
  <Frame w={26} h={26} rounded={13} stroke="#555555" flex="row" justify="center" items="center"><I n="history" s={14} c={K.strong} /></Frame>
  <Col gap={0}><T s={14} wt={600} c={K.strong} letterSpacing={-0.2}>Time Machine</T><T s={9} c={K.muted} letterSpacing={1.2} textCase="upper">for Maritime</T></Col>
</Row>

const TopNav = ({ session = 'Restock Q4 office supplies', status = 'live', branch = 'main', mode = null }) => {
  const st = { live: ['Ok', 'Agent running'], paused: ['Warn', 'Paused'], recovering: ['Info', 'Recovering'], idle: ['Neutral', 'Idle'], recorded: ['Warn', 'Recorded demo'], review: ['Warn', 'Awaiting review'] }[status]
  return <Frame name="Top navigation" w="fill" h={48} flex="row" items="center" justify="between" px={16} bg={K.side} strokeWeights={{ bottom: 1 }} stroke={K.line}>
    <Row gap={14}>
      <Brand />
      <Frame w={1} h={20} bg={K.line} />
      <Row gap={6}><I n="folder-clock" s={14} /><T s={13} c={K.muted}>Sessions</T><T s={13} c={K.faint}>/</T><T s={13} wt={500} c={K.strong}>{session}</T><I n="chevron-down" s={13} /></Row>
      <Pill t={st[0]}>{st[1]}</Pill>
      {mode ? <Pill t="Warn">{mode}</Pill> : null}
    </Row>
    <Row gap={10}>
      <Row gap={6} px={10} h={28} rounded={R.md} stroke={K.line2} bg={K.panel}>
        <I n="git-branch" s={13} c={K.bA} /><T mono s={12} c={K.strong}>{branch}</T><T s={11} c={K.faint}>· 3 branches</T><I n="chevrons-up-down" s={12} />
      </Row>
      <Row gap={6} px={8} h={28}>
        <Frame w={6} h={6} rounded={3} bg={K.ok} /><T s={12} c={K.muted}>Maritime · eu-west-1 · 38 ms</T>
      </Row>
      <IconBtn n="search" /><IconBtn n="settings-2" />
      <Frame w={26} h={26} rounded={13} bg="#2a2a2a" flex="row" justify="center" items="center"><T s={11} wt={600} c={K.strong}>AO</T></Frame>
    </Row>
  </Frame>
}

const ACTIONS = [
  { n: '01', title: 'Open northwind-supply.com', type: 'navigate', time: '09:41:02', r: 'ro', s: 'done' },
  { n: '02', title: 'Search “A4 copy paper 80gsm”', type: 'input.search', time: '09:41:09', r: 'ro', s: 'done' },
  { n: '03', title: 'Add A4 Copy Paper (box of 5) × 10', type: 'cart.add', time: '09:41:20', r: 'rev', s: 'done', ck: 'C1' },
  { n: '04', title: 'Add HP 26A toner cartridge × 2', type: 'cart.add', time: '09:41:34', r: 'rev', s: 'done' },
  { n: '05', title: 'Apply coupon OFFICE15', type: 'cart.coupon', time: '09:41:51', r: 'rev', s: 'done', ck: 'C2' },
  { n: '06', title: 'Remove “Ergonomic mesh chair”', type: 'cart.remove', time: '09:42:07', r: 'rev', s: 'done' },
  { n: '07', title: 'Change paper quantity 10 → 100', type: 'cart.update', time: '09:42:18', r: 'rev', s: 'warn' },
  { n: '08', title: 'Set delivery address to Warehouse B', type: 'form.submit', time: '09:42:30', r: 'cond', s: 'done' },
  { n: '09', title: 'Select next-day shipping (+$24.00)', type: 'cart.shipping', time: '09:42:44', r: 'rev', s: 'done', ck: 'C3' },
  { n: '10', title: 'Validate corporate card', type: 'payment.verify', time: '09:42:58', r: 'ro', s: 'fail' },
  { n: '11', title: 'Proceed to checkout', type: 'navigate', time: '09:43:05', r: 'rev', s: 'run' },
  { n: '12', title: 'Place order', type: 'order.submit', time: 'queued', r: 'irr', s: 'blocked' }
]

const ActionRow = ({ a, sel = false, check = null, dim = false, tag = null, hover = false }) => {
  const [ic, icc] = STAT[a.s]
  return <Frame name={'Action ' + a.n} w="fill" flex="row" gap={10} px={10} py={8} items="start" rounded={R.md}
    {...(sel ? { bg: K.hover, stroke: K.line2 } : hover ? { bg: K.panel } : {})} opacity={dim ? 0.45 : 1}>
    {check !== null ? <Frame w={14} h={14} rounded={3} flex="row" justify="center" items="center" {...(check ? { bg: K.strong } : { stroke: K.line2 })}>{check ? <I n="check" s={11} c={K.inv} /> : null}</Frame> : null}
    <Frame w={16} pt={1} flex="col" items="center"><I n={ic} s={15} c={icc} /></Frame>
    <Col w="fill" gap={4}>
      <Row w="fill" justify="between" gap={8}>
        <T s={13} wt={500} c={sel ? K.strong : K.text} w="fill" truncate maxLines={1}>{a.title}</T>
        {hover ? <Row gap={2}><IconBtn n="scan-search" box={22} s={13} c={K.text} outline /><IconBtn n="undo-2" box={22} s={13} c={K.text} outline /></Row> : <T mono s={11} c={K.faint} w={56} textAlign="right">{a.time}</T>}
      </Row>
      <Row gap={6}>
        <T mono s={11} c={K.faint}>#{a.n}</T>
        {tag ? null : <T mono s={11} c={K.muted}>{a.type}</T>}
        <Rev r={a.r} />
        {a.ck ? <Ckpt id={a.ck} /> : null}
        {tag}
      </Row>
    </Col>
  </Frame>
}

const Sidebar = ({ sel = null, hover = null, w = 300, actions = ACTIONS, title = 'Execution history', checks = null, extra = undefined }) =>
  <Frame name="Sidebar · Execution history" w={w} h="fill" flex="col" bg={K.side} strokeWeights={{ right: 1 }} stroke={K.line}>
    <Row w="fill" justify="between" px={14} h={44} strokeWeights={{ bottom: 1 }} stroke={K.line}>
      <Row gap={8}><T s={13} wt={600} c={K.strong}>{title}</T><T mono s={11} c={K.faint}>{actions.length}</T></Row>
      <Row gap={2}><IconBtn n="list-filter" box={26} s={14} /><IconBtn n="panel-left-close" box={26} s={14} /></Row>
    </Row>
    <Row w="fill" px={14} py={8} gap={6}>
      <Frame w="fill" h={28} flex="row" items="center" gap={6} px={8} rounded={R.md} bg={K.panel} stroke={K.line}>
        <I n="search" s={13} c={K.faint} /><T s={12} c={K.faint}>Filter actions</T>
      </Frame>
      <Frame h={28} flex="row" items="center" gap={4} px={8} rounded={R.md} stroke={K.line}><T s={12} c={K.muted}>All types</T><I n="chevron-down" s={12} /></Frame>
    </Row>
    <Col w="fill" h="fill" px={6} gap={1} overflow="hidden">
      {actions.map((a, i) => <ActionRow a={a} sel={sel === a.n} hover={hover === a.n} tag={a.tag || null} dim={!!a.dim} check={checks ? checks.includes(a.n) : null} />)}
    </Col>
    {extra === undefined ? <Row w="fill" px={14} h={48} justify="between" strokeWeights={{ top: 1 }} stroke={K.line}>
      <Row gap={6}><Kbd>Shift</Kbd><T s={11} c={K.faint}>click to select several</T></Row>
      <Btn k="Secondary" sz="Sm">Selective rollback…</Btn>
    </Row> : extra}
    <Frame name="Resize handle" position="absolute" x={w - 3} y={420} w={3} h={32} rounded={2} bg={K.line2} />
  </Frame>

// Light-themed website rendered inside the viewport (fictional store)
const CartLine = ({ name, meta, qty, price, total, flag = false, removed = false, narrow = false }) =>
  <Row w="fill" gap={14} py={12} strokeWeights={{ bottom: 1 }} stroke={K.sLine} opacity={removed ? 0.4 : 1}>
    <Frame w={44} h={44} rounded={6} bg="#f3f4f6" flex="row" justify="center" items="center"><I n={flag ? 'file-text' : 'package'} s={18} c={K.sMuted} /></Frame>
    <Col w="fill" gap={2}><T s={13} wt={600} c={K.sText}>{name}</T><T s={11} c={K.sMuted}>{meta}</T></Col>
    <Frame w={64} h={30} rounded={6} stroke={flag ? '#f59e0b' : K.sLine} strokeWidth={flag ? 2 : 1} flex="row" justify="center" items="center"><T s={13} wt={500} c={K.sText}>{qty}</T></Frame>
    {narrow ? null : <T s={12} c={K.sMuted} w={70} textAlign="right">{price}</T>}
    <T s={13} wt={600} c={K.sText} w={84} textAlign="right">{total}</T>
  </Row>

const StorePage = ({ variant = 'live', narrow = false }) => {
  const past = variant === 'c2'
  return <Frame name="Website · Northwind Supply cart" w="fill" h="fill" bg={K.sBg} flex="col" overflow="hidden">
    <Row w="fill" h={48} px={28} justify="between" strokeWeights={{ bottom: 1 }} stroke={K.sLine}>
      <Row gap={8}><Frame w={20} h={20} rounded={5} bg={K.sAcc} /><T s={15} wt={700} c={K.sText}>Northwind Supply</T><T s={11} c={K.sMuted}>  Business</T></Row>
      <Row gap={18}><T s={12} c={K.sMuted}>Paper</T><T s={12} c={K.sMuted}>Ink & toner</T><T s={12} c={K.sMuted}>Furniture</T><Row gap={4}><I n="shopping-cart" s={15} c={K.sText} /><T s={12} wt={600} c={K.sText}>{past ? '2' : '3'}</T></Row></Row>
    </Row>
    <Row w="fill" h="fill" px={narrow ? 20 : 28} pt={20} gap={narrow ? 18 : 28} items="start">
      <Col w="fill" gap={4}>
        <T s={20} wt={700} c={K.sText}>Your cart</T>
        <T s={12} c={K.sMuted}>Acme Corp · Procurement account</T>
        <Col w="fill" pt={8}>
          <CartLine name="A4 Copy Paper 80gsm — box of 5 reams" meta="SKU NW-PA4-80 · in stock" qty={past ? '10' : '100'} price="$28.99" total={past ? '$289.90' : '$2,899.00'} flag={!past} narrow={narrow} />
          <CartLine name="HP 26A Black Toner Cartridge" meta="SKU HP-CF226A · ships tomorrow" qty="2" price="$122.49" total="$244.98" narrow={narrow} />
          {past ? <CartLine name="Ergonomic Mesh Chair" meta="SKU NW-CH-210 · 2–4 days" qty="1" price="$219.00" total="$219.00" narrow={narrow} /> : null}
        </Col>
        {past ? null : <Col w="fill" pt={18} gap={8}><T s={12} wt={600} c={K.sText}>Saved for later (1)</T>
          <Row gap={10}><Frame w={32} h={32} rounded={6} bg="#f3f4f6" /><Col gap={1}><T s={12} c={K.sText}>Ergonomic Mesh Chair</T><T s={11} c={K.sMuted}>$219.00 · Move to cart</T></Col></Row></Col>}
      </Col>
      <Col w={narrow ? 210 : 250} gap={10} p={16} rounded={8} stroke={K.sLine}>
        <T s={13} wt={700} c={K.sText}>Order summary</T>
        <Row w="fill" justify="between"><T s={12} c={K.sMuted}>Subtotal</T><T s={12} c={K.sText}>{past ? '$753.88' : '$3,143.98'}</T></Row>
        <Row w="fill" justify="between"><T s={12} c={K.sMuted}>OFFICE15</T><T s={12} c={K.sAcc}>{past ? '−$113.08' : '−$471.60'}</T></Row>
        <Row w="fill" justify="between"><T s={12} c={K.sMuted}>Shipping</T><T s={12} c={K.sText}>{past ? 'Standard · $0.00' : 'Next-day · $24.00'}</T></Row>
        <Row w="fill" justify="between"><T s={12} c={K.sMuted}>Deliver to</T><T s={12} c={K.sText}>{past ? 'HQ · 1 Market St' : 'Warehouse B'}</T></Row>
        <Frame w="fill" h={1} bg={K.sLine} />
        <Row w="fill" justify="between"><T s={14} wt={700} c={K.sText}>Total</T><T s={14} wt={700} c={K.sText}>{past ? '$640.80' : '$2,696.38'}</T></Row>
        <Frame name="Checkout button" w="fill" h={36} rounded={6} bg={K.sAcc} flex="row" justify="center" items="center"><T s={13} wt={600} c="#ffffff">Proceed to checkout</T></Frame>
      </Col>
    </Row>
  </Frame>
}

const ModeSwitch = ({ mode = 'live' }) =>
  <Row name="View mode" gap={2} p={2} rounded={R.lg} bg={K.panel} stroke={K.line}>
    {[['live', 'Live browser', 'radio'], ['hist', 'Historical state', 'history'], ['cmp', 'Compare', 'columns-2']].map(([k, l, ic]) =>
      <Row gap={6} px={10} h={26} rounded={R.md} {...(mode === k ? { bg: K.hover, stroke: K.line2 } : {})}>
        <I n={ic} s={13} c={mode === k ? (k === 'hist' ? K.info : K.strong) : K.faint} /><T s={12} wt={500} c={mode === k ? K.strong : K.muted}>{l}</T>
      </Row>)}
  </Row>

const BrowserPane = ({ mode = 'live', agent = 'run', site = null, hideInput = false, overlay = null, snap = 'C2 · 09:41:51' }) => {
  const hist = mode === 'hist'
  return <Frame name="Live browser" w="fill" h="fill" flex="col" bg={K.bg}>
    <Row name="Browser toolbar" w="fill" h={44} px={12} justify="between" strokeWeights={{ bottom: 1 }} stroke={K.line}>
      <ModeSwitch mode={mode} />
      <Row gap={10}>
        {agent === 'run' ? <Row gap={8}><I n="loader-circle" s={14} c={K.info} /><T s={12} c={K.text}>Step 11 · Proceeding to checkout</T><T mono s={11} c={K.faint}>00:02:03</T></Row> : null}
        {agent === 'paused' ? <Row gap={8}><I n="pause" s={14} c={K.warn} /><T s={12} c={K.text}>Agent paused at step 11</T></Row> : null}
        {agent === 'recover' ? <Row gap={8}><I n="loader-circle" s={14} c={K.info} /><T s={12} c={K.text}>Agent paused · recovery running</T></Row> : null}
        <Frame w={1} h={18} bg={K.line} />
        <Row gap={4}>
          <Frame h={28} px={10} rounded={R.md} stroke={K.line2} flex="row" items="center" gap={6}><I n={agent === 'run' ? 'pause' : 'play'} s={13} c={K.text} /><T s={12} wt={500}>{agent === 'run' ? 'Pause' : 'Resume'}</T></Frame>
          <Frame h={28} px={10} rounded={R.md} stroke={K.line2} flex="row" items="center" gap={6}><I n="square" s={12} c={K.bad} /><T s={12} wt={500}>Stop</T></Frame>
        </Row>
      </Row>
    </Row>
    <Col w="fill" h="fill" p={12} gap={0}>
      <Frame name={hist ? 'Historical snapshot frame' : 'Browser frame'} w="fill" h="fill" flex="col" rounded={R.lg} overflow="hidden" stroke={hist ? K.info : K.line2} strokeWidth={hist ? 2 : 1}>
        {hist ? <Row name="Snapshot banner" w="fill" h={30} px={12} gap={8} bg={K.infoBg} strokeWeights={{ bottom: 1 }} stroke={K.infoLine}>
          <I n="history" s={13} c={K.info} /><T s={12} wt={600} c={K.info}>Historical snapshot · {snap}</T><T s={12} c={K.muted}>Read-only reconstruction — not the live site. Interactions are disabled.</T>
        </Row> : null}
        <Row name="Browser chrome" w="fill" h={38} px={10} gap={8} bg={K.panel} strokeWeights={{ bottom: 1 }} stroke={K.line}>
          <Row gap={2}><IconBtn n="arrow-left" box={24} s={14} /><IconBtn n="arrow-right" box={24} s={14} c={K.faint} /><IconBtn n="rotate-cw" box={24} s={13} /></Row>
          <Row w="fill" h={26} px={10} gap={8} rounded={R.md} bg={K.bg} stroke={K.line}>
            <I n={hist ? 'history' : 'lock'} s={12} c={hist ? K.info : K.faint} />
            <T mono s={12} c={K.text}>northwind-supply.com<Span color={K.muted}>/cart</Span></T>
            <Frame w="fill" />
            {hist ? <Chip t="info">snapshot</Chip> : <Chip t="ok" n="radio">live</Chip>}
          </Row>
          <Row gap={6}><T s={11} c={K.faint}>Maritime VM</T><T mono s={11} c={K.muted}>vm-7f3a</T></Row>
        </Row>
        <Frame name="Viewport" w="fill" h="fill" flex="col" overflow="hidden">
          {site || <StorePage variant={hist ? 'c2' : 'live'} />}
          {overlay}
        </Frame>
      </Frame>
    </Col>
    {hideInput ? null : <Row name="Agent instruction" w="fill" px={12} pb={12}>
      <Row w="fill" h={40} px={12} gap={10} rounded={R.lg} bg={K.panel} stroke={K.line2}>
        <I n="sparkles" s={14} c={K.muted} />
        <T s={13} c={K.faint} w="fill">Tell the agent what to do next — e.g. “keep paper at 10 boxes, then check out”</T>
        <Kbd>⌘ ↵</Kbd>
        <Frame w={26} h={26} rounded={R.md} bg={K.strong} flex="row" justify="center" items="center"><I n="arrow-up" s={14} c={K.inv} /></Frame>
      </Row>
    </Row>}
  </Frame>
}

const AgentCursor = ({ x, y, label = 'Agent · click “Proceed to checkout”', w = 250, h = 40 }) =>
  <Frame name="Agent target highlight" position="absolute" x={x} y={y} w={w} h={h} rounded={6} stroke={K.info} strokeWidth={2} strokeDash={[4, 3]}>
    <Frame position="absolute" x={0} y={h + 6} flex="row" items="center" gap={5} px={6} h={20} rounded={4} bg={K.info}><I n="mouse-pointer-2" s={11} c={K.inv} /><T s={11} wt={600} c={K.inv}>{label}</T></Frame>
  </Frame>

// ---------- Timeline ----------
// positions: x per action index on the main track
const TLX = (i) => 132 + i * 74
const Timeline = ({ h = 208, playhead = 11, sel = null, preview = null, showAlt = true, recovering = false, step = 74, x0 = 132, compact = false, reverted = [], yM = 92, nowLabel = null }) => {
  const TLX = (i) => x0 + i * step
  const yMain = yM, yAlt = 150, yHist = 40
  const nodes = ACTIONS.map((a, i) => ({ ...a, x: TLX(i) }))
  const kind = (a, i) => reverted.includes(a.n) ? 'Reverted' : a.s === 'fail' ? 'Failed' : a.r === 'irr' ? 'Irreversible' : (i + 1 === playhead ? 'Current' : (i + 1 > playhead ? 'Pending' : (a.ck ? 'Checkpoint' : 'Action')))
  const W = 1140
  return <Frame name="Timeline" w="fill" h={h} flex="col" bg={K.side} strokeWeights={{ top: 1 }} stroke={K.line}>
    <Row w="fill" h={38} px={12} justify="between" strokeWeights={{ bottom: 1 }} stroke={K.line}>
      <Row gap={12}>
        <T s={13} wt={600} c={K.strong}>Timeline</T>
        <Row gap={10}>
          <Row gap={5}><Frame w={14} h={2} bg={K.bA} /><T mono s={11} c={K.text}>main</T><T s={11} c={K.faint}>active</T></Row>
          <Row gap={5}><Frame w={14} h={2} bg={K.bH} /><T mono s={11} c={K.muted}>attempt-1</T><T s={11} c={K.faint}>historical</T></Row>
          {showAlt ? <Row gap={5}><Frame w={14} h={0} stroke={K.muted} strokeDash={[3, 2]} strokeWidth={1} /><T mono s={11} c={K.muted}>fix-paper-qty</T><T s={11} c={K.faint}>draft</T></Row> : null}
        </Row>
      </Row>
      <Row gap={14}>
        {compact ? null : <Row gap={8}>
          <Row gap={4}><Frame w={8} h={8} rotate={45} stroke={K.info} strokeWidth={1.5} /><T s={11} c={K.faint}>checkpoint</T></Row>
          <Row gap={4}><Frame w={8} h={8} rounded={4} bg={K.bad} /><T s={11} c={K.faint}>failed</T></Row>
          <Row gap={4}><Frame w={8} h={8} rounded={1} stroke={K.bad} strokeWidth={1.5} /><T s={11} c={K.faint}>irreversible</T></Row>
        </Row>}
        <Frame w={1} h={18} bg={K.line} />
        <Row gap={2}><IconBtn n="zoom-out" box={24} s={13} /><T mono s={11} c={K.muted}>1×</T><IconBtn n="zoom-in" box={24} s={13} /><IconBtn n="scan" box={24} s={13} /></Row>
      </Row>
    </Row>
    <Frame name="Tracks" w="fill" h="fill" overflow="hidden">
      {/* time ruler */}
      {Array.from({ length: 16 }, (_, i) => <Frame position="absolute" x={TLX(i) - 37} y={0} w={1} h={170} bg="#141414" />)}
      {['09:41:00', '09:41:30', '09:42:00', '09:42:30', '09:43:00'].map((t, i) => <T position="absolute" x={TLX(i * 3) - 50} y={6} mono s={10} c={K.faint}>{t}</T>)}
      {/* branch labels */}
      <Row position="absolute" x={12} y={yMain - 9} gap={6}><I n="git-branch" s={12} c={K.bA} /><T mono s={11} wt={500} c={K.strong}>main</T></Row>
      <Row position="absolute" x={12} y={yHist - 9} gap={6}><I n="git-branch" s={12} c={K.faint} /><T mono s={11} c={K.faint}>attempt-1</T></Row>
      {showAlt ? <Row position="absolute" x={12} y={yAlt - 9} gap={6}><I n="git-branch" s={12} c={K.muted} /><T mono s={11} c={K.muted}>fix-paper-qty</T></Row> : null}
      {/* historical branch: forks from C1, ended failed */}
      <Vector position="absolute" x={0} y={0} w={W} h={170} d={`M ${TLX(2)} ${yMain} C ${TLX(2) + 30} ${yMain} ${TLX(2) + 20} ${yHist} ${TLX(2) + 50} ${yHist} L ${TLX(5)} ${yHist}`} stroke={K.bH} strokeWidth={2} />
      {[3.2, 4.1, 5].map((p, i) => <Frame position="absolute" x={TLX(p) - 4} y={yHist - 4} w={8} h={8} rounded={4} bg={i === 2 ? K.badLine : K.bH} />)}
      <T position="absolute" x={TLX(5) + 10} y={yHist - 7} s={11} c={K.faint}>{compact ? 'abandoned' : 'abandoned · coupon rejected'}</T>
      {/* main track */}
      <Vector position="absolute" x={0} y={0} w={W} h={170} d={`M 100 ${yMain} L ${TLX(playhead - 1)} ${yMain}`} stroke={K.bA} strokeWidth={2} />
      <Vector position="absolute" x={0} y={0} w={W} h={170} d={`M ${TLX(playhead - 1)} ${yMain} L ${TLX(11) + 20} ${yMain}`} stroke={K.line2} strokeWidth={2} strokeDash={[3, 3]} />
      {/* draft alt branch from C2 */}
      {showAlt ? <Vector position="absolute" x={0} y={0} w={W} h={170} d={`M ${TLX(4)} ${yMain} C ${TLX(4) + 30} ${yMain} ${TLX(4) + 20} ${yAlt} ${TLX(4) + 50} ${yAlt} L ${TLX(7)} ${yAlt}`} stroke={K.muted} strokeWidth={1.5} strokeDash={[4, 3]} /> : null}
      {showAlt ? <Row position="absolute" x={TLX(7) + 8} y={yAlt - 10} gap={6} px={6} h={20} rounded={R.sm} stroke={K.line2} bg={K.panel}><I n="plus" s={11} c={K.muted} /><T s={11} c={K.muted}>{compact ? 'continue' : 'continue with new instructions'}</T></Row> : null}
      {/* preview rewind range */}
      {preview ? <Frame position="absolute" x={TLX(preview[0]) + 10} y={yMain - 22} w={TLX(preview[1]) - TLX(preview[0]) - 2} h={44} rounded={R.md} bg="#7dd3fc10" stroke={K.infoLine} strokeDash={[4, 3]} /> : null}
      {preview ? <Row position="absolute" x={TLX(preview[0]) + 16} y={yMain + 26} gap={5}><I n="undo-2" s={11} c={K.info} /><T s={11} c={K.info}>{preview[2]}</T></Row> : null}
      {/* checkpoint flags */}
      {nodes.filter(a => a.ck).map(a => <Row position="absolute" x={a.x - 10} y={yMain - 34} gap={3}><Frame w={1} h={14} bg={K.info} /><T mono s={10} wt={600} c={K.info}>{a.ck}</T></Row>)}
      {/* nodes */}
      {nodes.map((a, i) => <Frame position="absolute" x={a.x - 9} y={yMain - 9} w={18} h={18} flex="row" justify="center" items="center" {...(sel === a.n ? { stroke: K.strong, rounded: 9, strokeWidth: 1.5 } : {})}><Node k={kind(a, i)} /></Frame>)}
      {nodes.map((a) => <T position="absolute" x={a.x - 8} y={yMain + 12} mono s={10} c={sel === a.n ? K.strong : K.faint}>{a.n}</T>)}
      {/* playhead */}
      <Frame name="Playhead" position="absolute" x={TLX(playhead - 1) - 1} y={20} w={2} h={150} bg={recovering ? K.info : K.strong} />
      <Frame position="absolute" x={TLX(playhead - 1) - 22} y={18} px={5} h={16} rounded={3} bg={recovering ? K.info : K.strong} flex="row" items="center"><T mono s={10} wt={600} c={K.inv}>{nowLabel || (recovering ? 'RESTORING' : 'NOW')}</T></Frame>
    </Frame>
  </Frame>
}

const Scrim = ({ o = 0.62 }) => <Frame name="Scrim" position="absolute" x={0} y={0} w={1440} h={900} bg="#000000" opacity={o} />

const Screen = ({ name, children }) =>
  <Frame name={name} w={1440} h={900} flex="col" bg={K.bg} overflow="hidden">{children}</Frame>

const Section = ({ title, right = null, children, gap = 8, pt = 10, pb = 10 }) =>
  <Col w="fill" gap={gap} pt={pt} pb={pb} strokeWeights={{ bottom: 1 }} stroke={K.line}>
    <Row w="fill" justify="between"><Eyebrow>{title}</Eyebrow>{right}</Row>
    {children}
  </Col>

const KV = ({ k, v, mono = false, c = K.text }) => <Row w="fill" justify="between" gap={12}><T s={12} c={K.muted}>{k}</T><T s={12} c={c} mono={mono}>{v}</T></Row>

const DiffRow = ({ field, before, after, t = 'neutral', note = null, fw = 150, py = 8 }) => {
  const col = { ok: K.ok, warn: K.warn, bad: K.bad, neutral: K.muted, info: K.info }[t]
  return <Row w="fill" gap={0} items="stretch" strokeWeights={{ bottom: 1 }} stroke={K.line}>
    <Frame w={3} h="fill" bg={t === 'neutral' ? K.line : col} />
    <Row w={fw} px={10} py={py}><T s={12} c={K.muted}>{field}</T></Row>
    <Row w="fill" px={10} py={py} gap={6}><T mono s={12} c={K.muted} textDecoration={t !== 'neutral' ? 'strikethrough' : 'none'}>{before}</T></Row>
    <Row w={20} justify="center"><I n="arrow-right" s={12} c={K.faint} /></Row>
    <Row w="fill" px={10} py={py} gap={6}><T mono s={12} c={t === 'neutral' ? K.muted : col}>{after}</T>{note ? <T s={11} c={K.faint}>{note}</T> : null}</Row>
  </Row>
}

const Modal = ({ name = 'Dialog', w = 1080, h = 800, x = 180, y = 50, children }) =>
  <Frame name={name} position="absolute" x={x} y={y} w={w} h={h} flex="col" rounded={R.xl} bg={K.panel} stroke={K.line2} overflow="hidden" shadow="0 24 64 #000000cc">{children}</Frame>
const Banner = ({ t = 'info', n = 'eye', title, children }) => {
  const [fg, bgc, ln] = TONES[t]
  return <Row w="fill" gap={10} px={12} py={10} rounded={R.lg} bg={bgc} stroke={ln} items="start">
    <I n={n} s={15} c={fg} />
    <Col w="fill" gap={2}><T s={13} wt={600} c={fg}>{title}</T>{children ? <T s={12} c={K.text} w="fill" lineHeight={17}>{children}</T> : null}</Col>
  </Row>
}
const Stat = ({ v, l, t = 'neutral' }) => <Col w="fill" gap={2} px={14} py={10}>
  <T s={20} wt={600} c={{ ok: K.ok, warn: K.warn, bad: K.bad, neutral: K.strong, info: K.info }[t]} letterSpacing={-0.4}>{v}</T>
  <T s={12} c={K.muted}>{l}</T>
</Col>
const PlanItem = ({ i, n, title, inverse, t = 'ok', chip, dep = null, last = false }) => {
  const fg = { ok: K.ok, warn: K.warn, bad: K.bad, neutral: K.muted, info: K.info }[t]
  return <Row w="fill" gap={12} items="start">
    <Col w={22} items="center" h="fill">
      <Frame w={22} h={22} rounded={11} stroke={K.line2} bg={K.bg} flex="row" justify="center" items="center"><T mono s={11} c={K.text}>{i}</T></Frame>
      {last ? null : <Frame w={1} h="fill" bg={K.line} />}
    </Col>
    <Col w="fill" gap={3} pb={last ? 0 : 12}>
      <Row w="fill" gap={8} justify="between">
        <Row gap={8}><T mono s={11} c={K.faint}>#{n}</T><T s={13} wt={500} c={K.strong}>{title}</T></Row>
        <Chip t={t} n={t === 'ok' ? 'shield-check' : t === 'warn' ? 'triangle-alert' : 'circle'}>{chip}</Chip>
      </Row>
      <Row gap={6}><I n="corner-down-right" s={12} c={K.faint} /><T mono s={11} c={K.muted}>{inverse}</T></Row>
      {dep ? <T s={11} c={fg === K.ok ? K.faint : fg}>{dep}</T> : null}
    </Col>
  </Row>
}

const withState = (map) => ACTIONS.map(a => map[a.n] ? { ...a, ...map[a.n] } : a)
const Progress = ({ parts }) => <Row w="fill" gap={3}>{parts.map(([w, c]) => <Frame w={w} h={4} rounded={2} bg={c} />)}</Row>
const CheckRow = ({ field, exp, act, r = 'pass', src, last = false }) => {
  const m = { pass: ['circle-check', K.ok, 'Match'], fail: ['circle-x', K.bad, 'Mismatch'], unv: ['circle-help', K.warn, 'Unverified'], pend: ['circle-dashed', K.faint, 'Pending'] }[r]
  return <Row w="fill" gap={0} strokeWeights={{ bottom: last ? 0 : 1 }} stroke={K.line} {...(r === 'fail' ? { bg: '#f8717109' } : r === 'unv' ? { bg: '#fbbf2408' } : {})}>
    <Row w={130} px={12} py={8}><T s={12} c={K.text}>{field}</T></Row>
    <Row w="fill" px={12} py={8}><T mono s={12} c={K.muted}>{exp}</T></Row>
    <Row w="fill" px={12} py={8}><T mono s={12} c={r === 'fail' ? K.bad : r === 'unv' ? K.warn : K.text}>{act}</T></Row>
    <Row w={96} px={12} py={8}><T mono s={11} c={K.faint}>{src}</T></Row>
    <Row w={110} px={12} py={8} gap={6}><I n={m[0]} s={13} c={m[1]} /><T s={12} wt={500} c={m[1]}>{m[2]}</T></Row>
  </Row>
}
const CheckHead = () => <Row w="fill" bg={K.raised} strokeWeights={{ bottom: 1 }} stroke={K.line}>
  <Row w={130} px={12} py={6}><T s={11} c={K.faint}>Field</T></Row><Row w="fill" px={12} py={6}><T s={11} c={K.faint}>Expected · C2</T></Row>
  <Row w="fill" px={12} py={6}><T s={11} c={K.faint}>Actual · live now</T></Row><Row w={96} px={12} py={6}><T s={11} c={K.faint}>Source</T></Row><Row w={110} px={12} py={6}><T s={11} c={K.faint}>Result</T></Row>
</Row>
const Shot = ({ label, sub, t = 'neutral', variant = 'c2', h = 150 }) => {
  const [fg, , ln] = TONES[t]
  return <Col w="fill" gap={6}>
    <Col w="fill" h={h} rounded={R.md} stroke={ln} overflow="hidden" bg="#ffffff">
      <Row w="fill" h={16} px={6} gap={4} bg="#f3f4f6"><Frame w={5} h={5} rounded={3} bg="#d1d5db" /><Frame w={5} h={5} rounded={3} bg="#d1d5db" /><Frame w={80} h={6} rounded={3} bg="#e5e7eb" /></Row>
      <Col w="fill" p={10} gap={6}>
        <Row gap={5}><Frame w={10} h={10} rounded={3} bg={K.sAcc} /><Frame w={60} h={6} rounded={3} bg="#111827" /></Row>
        <Frame w={50} h={8} rounded={3} bg="#111827" />
        {[variant === 'c2' ? '10' : variant, '2'].map(q => <Row w="fill" gap={6}><Frame w={16} h={16} rounded={3} bg="#f3f4f6" /><Frame w="fill" h={6} rounded={3} bg="#e5e7eb" /><Frame w={22} h={12} rounded={2} stroke={q === '100' ? '#f59e0b' : '#d1d5db'} flex="row" justify="center" items="center"><T s={7} c="#111827">{q}</T></Frame></Row>)}
        <Row w="fill" justify="end"><Frame w={50} h={12} rounded={3} bg={K.sAcc} /></Row>
      </Col>
    </Col>
    <Row gap={6}><Frame w={6} h={6} rounded={3} bg={fg} /><T s={12} wt={500} c={K.text}>{label}</T><T s={11} c={K.faint}>{sub}</T></Row>
  </Col>
}
