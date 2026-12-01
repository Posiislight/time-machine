return <Screen name="12 — Demonstration entry point">
  <Frame name="slot:nav" w="fill" h={48} />
  <Row w="fill" h="fill" items="stretch">
    <Frame name="slot:left" w={240} h="fill" />
    <Frame name="slot:main" w="fill" h="fill" />
  </Row>
</Screen>
//== nav
return <TopNav session="Demonstration mode" status="recorded" />
//== left
const Item = ({ n, l, on }) => <Row w="fill" h={30} px={10} gap={8} rounded={R.md} {...(on ? { bg: K.hover, stroke: K.line2 } : {})}><I n={n} s={14} c={on ? K.strong : K.muted} /><T s={13} wt={500} c={on ? K.strong : K.text}>{l}</T></Row>
return <Col w={240} h="fill" p={12} gap={4} bg={K.side} strokeWeights={{ right: 1 }} stroke={K.line}>
  <Item n="layers" l="All sessions" />
  <Item n="play-circle" l="Demonstration mode" on />
  <Item n="archive" l="Archived" />
  <Frame w="fill" h="fill" />
  <Col w="fill" gap={4} p={10} rounded={R.md} bg={K.warnBg} stroke={K.warnLine}><Row gap={6}><I n="film" s={13} c={K.warn} /><T s={12} wt={600} c={K.warn}>Recorded</T></Row><T s={11} c={K.muted} w="fill" lineHeight={15}>Scenarios replay a saved run. No real website or account is touched.</T></Col>
</Col>
//== main
const Card = ({ n, title, sub, steps, tag, tagT = 'neutral', children, k = 'rev' }) => <Col w="fill" gap={12} p={16} rounded={R.xl} bg={K.panel} stroke={K.line}>
  <Row w="fill" justify="between"><Row gap={8}><Frame w={22} h={22} rounded={11} stroke={K.line2} flex="row" justify="center" items="center"><T mono s={11} c={K.text}>{n}</T></Frame><T s={14} wt={600} c={K.strong}>{title}</T></Row><Chip t="warn" n="film">Recorded</Chip></Row>
  <T s={12} c={K.muted} w="fill" lineHeight={17}>{sub}</T>
  <Frame w="fill" h={64} rounded={R.md} bg={K.bg} stroke={K.line} overflow="hidden">{children}</Frame>
  <Col w="fill" gap={5}>{steps.map(s => <Row gap={7} items="start" w="fill"><I n="chevron-right" s={12} c={K.faint} /><T s={12} c={K.text} w="fill">{s}</T></Row>)}</Col>
  <Row w="fill" justify="between"><Row gap={6}><Chip t={tagT} n={k === 'irr' ? 'lock' : 'rotate-ccw'}>{tag}</Chip><T s={11} c={K.faint}>~3 min</T></Row><IBtn n="play" k="primary">Play scenario</IBtn></Row>
</Col>
const Spark = ({ pts, c = K.bA }) => <Vector position="absolute" x={0} y={0} w={380} h={64} d={pts} stroke={c} strokeWidth={2} />
const Dot = ({ x, y, k = 'a' }) => <Frame position="absolute" x={x - 5} y={y - 5} w={10} h={10} {...(k === 'a' ? { rounded: 5, bg: K.muted } : k === 'c' ? { rotate: 45, stroke: K.info, strokeWidth: 1.5 } : k === 'x' ? { rounded: 5, bg: K.bad } : { rounded: 1, stroke: K.bad, strokeWidth: 1.5 })} />
return <Col w="fill" h="fill" bg={K.bg} px={40} pt={32} pb={24} gap={20}>
  <Col gap={6}>
    <Row gap={8}><T s={22} wt={600} c={K.strong} letterSpacing={-0.5}>Try Time Machine on a recorded agent run</T></Row>
    <T s={13} c={K.muted} w="fill">Each scenario replays a real agent session so you can rewind it. Same interface, same controls — recorded data instead of a live website.</T>
  </Col>
  <Row w="fill" gap={14} items="start">
    <Card n="1" title="Shopping agent" sub="The agent changed the wrong cart quantity. Find the mistake and reverse it." tag="Reversible" tagT="ok" steps={['Spot the 10 → 100 quantity change', 'Preview the rollback', 'Verify the cart matches checkpoint C2']}>
      <Spark pts="M 16 40 L 316 40" /><Dot x={40} y={40} k="c" /><Dot x={110} y={40} /><Dot x={180} y={40} k="c" /><Dot x={250} y={40} k="x" />
    </Card>
    <Card n="2" title="Workplace agent" sub="The agent edited project records. Undo only the bad ticket changes and keep the rest." tag="Selective" tagT="info" steps={['Select the wrong owner changes', 'See which later edits depend on them', 'Reverse just those, verify the board']}>
      <Spark pts="M 16 40 L 316 40" /><Spark pts="M 100 40 C 120 40 120 18 140 18 L 316 18" c={K.muted} /><Dot x={50} y={40} /><Dot x={120} y={40} k="c" /><Dot x={200} y={18} /><Dot x={280} y={18} />
    </Card>
    <Card n="3" title="Irreversible action" sub="The agent sent an email and placed an order. See what can’t be undone and what can be compensated." tag="Irreversible" tagT="bad" k="irr" steps={['Review what already left the system', 'Understand why it can’t be reversed', 'Approve a compensating action']}>
      <Spark pts="M 16 40 L 316 40" /><Dot x={60} y={40} k="c" /><Dot x={160} y={40} /><Dot x={230} y={40} k="i" /><Dot x={290} y={40} k="i" />
    </Card>
  </Row>
  <Col w="fill" gap={12} p={18} rounded={R.xl} bg={K.panel} stroke={K.line2}>
    <Row w="fill" justify="between"><Row gap={8}><I n="zap" s={15} c={K.ok} /><T s={14} wt={600} c={K.strong}>Start a custom agent task</T></Row><Chip t="ok" n="radio">Live · uses real credit</Chip></Row>
    <T s={12} c={K.muted} w="fill">Runs on a Maritime machine with a fresh browser. Time Machine records every action so you can rewind it.</T>
    <Row w="fill" gap={8}>
      <Row w="fill" h={40} px={12} gap={10} rounded={R.lg} bg={K.bg} stroke={K.line2}><I n="sparkles" s={14} c={K.muted} /><T s={13} c={K.faint} w="fill">Describe what the agent should do — e.g. “add three monitors to a cart on northwind-supply.com”</T></Row>
      <IBtn n="play" k="primary">Start live task</IBtn>
    </Row>
    <Row gap={14}><Row gap={6}><I n="shield-check" s={12} c={K.faint} /><T s={11} c={K.faint}>Sandboxed browser</T></Row><Row gap={6}><I n="lock" s={12} c={K.faint} /><T s={11} c={K.faint}>Irreversible actions need your approval</T></Row></Row>
  </Col>
  <Row w="fill" gap={20}>
    <Row gap={6}><Chip t="warn" n="film">Recorded</Chip><T s={11} c={K.muted}>saved run, nothing real changes</T></Row>
    <Row gap={6}><Chip t="ok" n="radio">Live</Chip><T s={11} c={K.muted}>real machine, real side effects</T></Row>
  </Row>
</Col>
