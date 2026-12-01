return <Screen name="11 — Session management">
  <Frame name="slot:nav" w="fill" h={48} />
  <Row w="fill" h="fill" items="stretch">
    <Frame name="slot:left" w={240} h="fill" />
    <Frame name="slot:main" w="fill" h="fill" />
  </Row>
</Screen>
//== nav
return <TopNav session="All sessions" status="idle" />
//== left
const Item = ({ n, l, c, on }) => <Row w="fill" h={30} px={10} gap={8} rounded={R.md} {...(on ? { bg: K.hover, stroke: K.line2 } : {})}><I n={n} s={14} c={on ? K.strong : K.muted} /><T s={13} wt={500} c={on ? K.strong : K.text} w="fill">{l}</T><T mono s={11} c={K.faint}>{c}</T></Row>
return <Col w={240} h="fill" p={12} gap={4} bg={K.side} strokeWeights={{ right: 1 }} stroke={K.line}>
  <Btn k="Primary">New session</Btn>
  <Frame w="fill" h={10} />
  <Item n="layers" l="All sessions" c="14" on />
  <Item n="radio" l="Running" c="2" />
  <Item n="triangle-alert" l="Needs attention" c="2" />
  <Item n="archive" l="Archived" c="31" />
  <Frame w="fill" h={14} />
  <Eyebrow>Websites</Eyebrow>
  <Item n="globe" l="northwind-supply.com" c="5" />
  <Item n="globe" l="projects.acme.app" c="4" />
  <Item n="globe" l="mail.acme.co" c="3" />
  <Frame w="fill" h="fill" />
  <Row w="fill" gap={8} p={10} rounded={R.md} stroke={K.line}><I n="play-circle" s={14} c={K.warn} /><Col gap={1}><T s={12} wt={500} c={K.text}>Demonstration mode</T><T s={11} c={K.muted}>Recorded sessions</T></Col></Row>
</Col>
//== main
const COLS = [['Session', 'fill'], ['Status', 150], ['Website', 168], ['Actions', 64], ['Checkpoints', 88], ['Recovery', 150], ['Last activity', 100], ['', 150]]
const Cell = ({ w, children }) => w === 'fill' ? <Row w="fill" px={10}>{children}</Row> : <Row w={w} px={10}>{children}</Row>
const ROWS = [
  ['Restock Q4 office supplies', 'Awaiting review', 'Warn', 'northwind-supply.com', '12', '3', ['Partially restored', 'warn'], '2 min ago', true],
  ['Sprint 42 – update ticket owners', 'Running', 'Ok', 'projects.acme.app', '23', '5', ['Not needed', 'neutral'], 'now', false],
  ['Q4 vendor invoice reconciliation', 'Paused', 'Warn', 'projects.acme.app', '31', '6', ['Restored · verified', 'ok'], '18 min ago', false],
  ['Customer reply drafts – EMEA', 'Completed', 'Neutral', 'mail.acme.co', '14', '2', ['Unable to verify', 'warn'], '1 h ago', false],
  ['Competitor pricing scrape', 'Completed', 'Neutral', 'northwind-supply.com', '9', '1', ['Not needed', 'neutral'], 'Yesterday', false],
  ['Archive stale projects', 'Failed', 'Bad', 'projects.acme.app', '17', '4', ['Restoration failed', 'bad'], 'Yesterday', false],
  ['Renew SSL certificates', 'Completed', 'Neutral', 'mail.acme.co', '6', '0', ['Not needed', 'neutral'], '2 days ago', false],
  ['Book Berlin offsite travel', 'Completed', 'Neutral', 'northwind-supply.com', '22', '3', ['Restored · verified', 'ok'], '3 days ago', false],
]
return <Col w="fill" h="fill" bg={K.bg}>
  <Row w="fill" px={24} pt={20} pb={14} justify="between" items="end">
    <Col gap={3}><T s={18} wt={600} c={K.strong} letterSpacing={-0.3}>Sessions</T><T s={12} c={K.muted}>Recent agent sessions on your Maritime workspace</T></Col>
    <Row gap={8}>
      <Row w={260} h={32} px={10} gap={6} rounded={R.md} bg={K.panel} stroke={K.line}><I n="search" s={13} c={K.faint} /><T s={12} c={K.faint}>Search sessions or websites</T></Row>
      <IBtn n="list-filter">Filter</IBtn>
    </Row>
  </Row>
  <Row w="fill" px={24} gap={0} strokeWeights={{ bottom: 1 }} stroke={K.line}><Tab on>All</Tab><Tab>Running</Tab><Tab>Needs attention</Tab><Tab>Recovered</Tab></Row>
  <Col w="fill" px={24} pt={4}>
    <Row w="fill" h={34} strokeWeights={{ bottom: 1 }} stroke={K.line}>{COLS.map(([l, w]) => <Cell w={w}><T s={11} c={K.faint}>{l}</T></Cell>)}</Row>
    {ROWS.map(([name, st, tone, site, acts, cks, [rec, rt], last, sel]) => <Row w="fill" h={52} strokeWeights={{ bottom: 1 }} stroke="#161616" {...(sel ? { bg: K.hover } : {})}>
      <Cell w="fill"><Col gap={1}><T s={13} wt={500} c={K.strong}>{name}</T><T mono s={11} c={K.faint}>ses_{name.length}f{acts}a</T></Col></Cell>
      <Cell w={150}><Pill t={tone}>{st}</Pill></Cell>
      <Cell w={168}><Row gap={6}><I n="globe" s={12} c={K.faint} /><T s={12} c={K.text}>{site}</T></Row></Cell>
      <Cell w={64}><T mono s={12} c={K.text}>{acts}</T></Cell>
      <Cell w={88}><Row gap={5}><Frame w={7} h={7} rotate={45} stroke={cks === '0' ? K.faint : K.info} strokeWidth={1.5} /><T mono s={12} c={K.text}>{cks}</T></Row></Cell>
      <Cell w={150}><Chip t={rt}>{rec}</Chip></Cell>
      <Cell w={100}><T s={12} c={K.muted}>{last}</T></Cell>
      <Cell w={150}><Row gap={4}><Btn k="Secondary" sz="Sm">{st === 'Running' ? 'Open' : 'Resume'}</Btn><IconBtn n="scan-search" box={26} s={14} /><IconBtn n="archive" box={26} s={14} /></Row></Cell>
    </Row>)}
  </Col>
  <Row w="fill" px={24} py={12} justify="between"><T s={12} c={K.faint}>Showing 8 of 14 · 31 archived</T><Row gap={6}><Kbd>J</Kbd><Kbd>K</Kbd><T s={11} c={K.faint}>navigate · ↵ open</T></Row></Row>
</Col>
