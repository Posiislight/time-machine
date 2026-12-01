return <Screen name="06 — Dependency-aware selective rollback">
  <Frame name="slot:nav" w="fill" h={48} />
  <Row w="fill" h="fill" items="stretch">
    <Frame name="slot:side" w={300} h="fill" />
    <Col w="fill" h="fill">
      <Frame name="slot:explain" w="fill" h="hug" />
      <Frame name="slot:graph" w="fill" h="fill" />
    </Col>
    <Frame name="slot:plan" w={420} h="fill" />
  </Row>
</Screen>
//== nav
return <TopNav status="paused" />
//== side
return <Sidebar sel="07" checks={['07']} title="Select actions" actions={withState({
  '03': { dim: true }, '09': { tag: <Chip t="warn" n="link">linked</Chip> }, '11': { tag: <Chip t="warn" n="link">linked</Chip> },
  '04': { tag: <Chip t="ok">independent</Chip> }, '06': { tag: <Chip t="ok">independent</Chip> }, '08': { tag: <Chip t="warn" n="triangle-alert">conflict</Chip> }
})} extra={<Row w="fill" px={14} h={48} justify="between" strokeWeights={{ top: 1 }} stroke={K.line}><T s={12} c={K.muted}>1 selected · 2 dependents</T><Btn k="Ghost" sz="Sm">Clear</Btn></Row>} />
//== explain
const Mini = ({ title, sub, on, t }) => <Col w="fill" gap={8} p={12} rounded={R.lg} stroke={on ? K.line2 : K.line} bg={on ? K.hover : K.panel}>
  <Row gap={8} w="fill" justify="between"><Row gap={6}><I n={on ? 'list-checks' : 'history'} s={14} c={on ? K.strong : K.muted} /><T s={13} wt={600} c={on ? K.strong : K.text}>{title}</T></Row>{on ? <Chip t="info">this mode</Chip> : null}</Row>
  <Row w="fill" gap={4} h={14}>{[1, 2, 3, 4, 5, 6, 7, 8, 9].map(i => {
    const hit = on ? [5, 7, 9].includes(i) : i >= 4
    return <Frame w="fill" h={14} rounded={3} {...(hit ? { bg: on ? '#4ade8040' : '#7dd3fc30', stroke: on ? K.okLine : K.infoLine } : { bg: K.raised })} />
  })}</Row>
  <T s={11} c={K.muted} w="fill" lineHeight={15}>{sub}</T>
</Col>
return <Row w="fill" gap={12} px={20} py={14} strokeWeights={{ bottom: 1 }} stroke={K.line} bg={K.side}>
  <Mini title="Rewind timeline" sub="Goes back to a checkpoint. Everything after it is undone, even unrelated work." />
  <Mini on title="Selective rollback" sub="Undoes only the chosen action and what depends on it. Everything else is kept." />
</Row>
//== graph
const N = ({ x, y, n, title, kind }) => {
  const st = { sel: [K.strong, K.hover, K.strong], dep: [K.warn, K.warnBg, K.warnLine], ind: [K.ok, K.okBg, K.okLine], root: [K.muted, K.panel, K.line2], conf: [K.warn, K.panel, K.warnLine] }[kind]
  const lab = { sel: 'will be reversed', dep: 'reversed with it', ind: 'stays unchanged', root: 'upstream · kept', conf: 'kept · see conflict' }[kind]
  return <Col position="absolute" x={x} y={y} w={150} gap={3} p={10} rounded={R.md} bg={st[1]} stroke={kind === 'sel' ? K.strong : st[2]} strokeWidth={kind === 'sel' ? 1.5 : 1}>
    <Row gap={6}><T mono s={11} c={K.faint}>#{n}</T><T s={12} wt={500} c={K.strong} w="fill" truncate maxLines={1}>{title}</T></Row>
    <Row gap={5}><Frame w={6} h={6} rounded={3} bg={st[0]} /><T s={11} c={st[0]}>{lab}</T></Row>
  </Col>
}
const E = ({ d, c = K.line2, dash = null }) => <Vector position="absolute" x={0} y={0} w={720} h={420} d={d} stroke={c} strokeWidth={1.5} {...(dash ? { strokeDash: dash } : {})} />
return <Col name="Dependency graph" w="fill" h="fill" bg={K.bg}>
  <Row w="fill" h={40} px={20} justify="between" strokeWeights={{ bottom: 1 }} stroke={K.line}>
    <Row gap={8}><T s={13} wt={600} c={K.strong}>Dependencies</T><T s={12} c={K.muted}>arrows = “was computed from”</T></Row>
    <Row gap={12}>
      <Row gap={5}><Frame w={8} h={8} rounded={2} bg={K.strong} /><T s={11} c={K.muted}>selected</T></Row>
      <Row gap={5}><Frame w={8} h={8} rounded={2} bg={K.warn} /><T s={11} c={K.muted}>dependent</T></Row>
      <Row gap={5}><Frame w={8} h={8} rounded={2} bg={K.ok} /><T s={11} c={K.muted}>independent</T></Row>
    </Row>
  </Row>
  <Frame w="fill" h="fill" overflow="hidden">
    <E d="M 170 82 L 195 82" />
    <E d="M 345 82 L 370 82" c={K.warn} />
    <E d="M 520 82 L 545 82" c={K.warn} />
    <E d="M 445 176 L 445 110" c={K.warn} dash={[4, 3]} />
    <E d="M 345 176 L 445 176" c={K.warn} dash={[4, 3]} />
    <N x={20} y={60} n="03" title="Add paper × 10" kind="root" />
    <N x={195} y={60} n="07" title="Paper 10 → 100" kind="sel" />
    <N x={370} y={60} n="09" title="Next-day ship." kind="dep" />
    <N x={545} y={60} n="11" title="Checkout" kind="dep" />
    <N x={195} y={160} n="08" title="Address → WH B" kind="conf" />
    <N x={20} y={260} n="04" title="Add toner × 2" kind="ind" />
    <N x={195} y={260} n="06" title="Remove chair" kind="ind" />
    <N x={370} y={260} n="10" title="Validate card" kind="ind" />
    <Row position="absolute" x={20} y={148} gap={5}><I n="link" s={12} c={K.warn} /><T s={11} c={K.warn}>#09 depends on #07 and on #08</T></Row>
    <Col position="absolute" x={20} y={340} w={640} gap={4}><Eyebrow>Safe to leave unchanged</Eyebrow><T s={12} c={K.muted}>#04, #06 and #10 share no state with #07, #09 or #11 and are not touched.</T></Col>
  </Frame>
</Col>
//== plan
return <Col name="Selective rollback plan" w={420} h="fill" bg={K.side} strokeWeights={{ left: 1 }} stroke={K.line}>
  <Row w="fill" h={44} px={16} justify="between" strokeWeights={{ bottom: 1 }} stroke={K.line}><T s={13} wt={600} c={K.strong}>Selective rollback plan</T><Chip t="info" n="flask-conical">Dry run</Chip></Row>
  <Col w="fill" h="fill" p={16} gap={14}>
    <Banner t="info" n="eye" title="Nothing has been executed yet.">Review the sequence below. The live site changes only after you confirm.</Banner>
    <Col w="fill" gap={8}><Eyebrow>Rollback sequence · newest first</Eyebrow>
      <Col w="fill">
        <PlanItem i="1" n="11" title="Abandon checkout" inverse="checkout.abandon(cs_91f…)" chip="Dependent" t="warn" />
        <PlanItem i="2" n="09" title="Shipping → Standard" inverse="cart.shipping = standard" chip="Conditional" t="warn" dep="Standard may be unavailable for Warehouse B" />
        <PlanItem i="3" n="07" title="Paper qty → 10" inverse="PATCH /cart/items/8812 { qty: 10 }" chip="Selected" t="ok" last />
      </Col>
    </Col>
    <Col w="fill" gap={8} p={12} rounded={R.lg} bg={K.warnBg} stroke={K.warnLine}>
      <Row gap={6}><I n="triangle-alert" s={14} c={K.warn} /><T s={13} wt={600} c={K.warn}>Conflicting state change</T></Row>
      <T s={12} c={K.text} w="fill" lineHeight={17}>#08 set the address to Warehouse B and is being kept. Standard shipping is not offered there, so restoring it may be rejected.</T>
      <Row gap={6}><Row h={24} px={8} rounded={R.sm} bg={K.hover} stroke={K.line2}><T s={11} wt={500} c={K.strong}>Also reverse #08</T></Row><Row h={24} px={8} rounded={R.sm} stroke={K.line}><T s={11} wt={500} c={K.muted}>Keep and continue</T></Row></Row>
    </Col>
    <Col w="fill" gap={6}><Eyebrow>Result</Eyebrow>
      <Row gap={14}><Col gap={1}><T s={18} wt={600} c={K.ok}>3</T><T s={11} c={K.muted}>reversed</T></Col><Col gap={1}><T s={18} wt={600} c={K.strong}>5</T><T s={11} c={K.muted}>unchanged</T></Col><Col gap={1}><T s={18} wt={600} c={K.warn}>1</T><T s={11} c={K.muted}>conflict</T></Col></Row>
    </Col>
  </Col>
  <Row w="fill" p={16} gap={8} justify="end" strokeWeights={{ top: 1 }} stroke={K.line}><Btn k="Ghost">Cancel</Btn><IBtn n="history" k="primary">Confirm selective rollback</IBtn></Row>
</Col>
