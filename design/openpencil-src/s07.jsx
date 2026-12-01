return <Screen name="07 — Recovery in progress">
  <Frame name="slot:nav" w="fill" h={48} />
  <Row w="fill" h="fill" items="stretch">
    <Frame name="slot:side" w={300} h="fill" />
    <Col w="fill" h="fill">
      <Frame name="slot:head" w="fill" h="hug" />
      <Row w="fill" h="fill" items="stretch">
        <Frame name="slot:ops" w={500} h="fill" />
        <Frame name="slot:live" w="fill" h="fill" />
      </Row>
      <Frame name="slot:timeline" w="fill" h={160} />
    </Col>
  </Row>
</Screen>
//== nav
return <TopNav status="recovering" />
//== side
return <Sidebar sel="08" extra={null} actions={withState({
  '07': { tag: <Chip t="neutral" n="clock">queued</Chip> },
  '08': { s: 'run', tag: <Chip t="info" n="undo-2">reverting</Chip> },
  '09': { s: 'reverted', tag: <Chip t="ok" n="check">reverted</Chip>, dim: true },
  '11': { s: 'reverted', tag: <Chip t="ok" n="check">reverted</Chip>, dim: true },
  '12': { dim: true }
})} />
//== head
return <Col name="Recovery header" w="fill" px={20} pt={16} pb={14} gap={12} strokeWeights={{ bottom: 1 }} stroke={K.line}>
  <Row w="fill" justify="between" items="start">
    <Col gap={4}>
      <Row gap={8}><I n="loader-circle" s={16} c={K.info} /><T s={18} wt={600} c={K.strong} letterSpacing={-0.3}>Restoring main to C2</T><Chip t="info">step 3 of 4</Chip></Row>
      <T s={12} c={K.muted}>Started 09:45:01 · 00:06 elapsed · agent paused · nothing is marked restored until it is verified</T>
    </Col>
    <Row gap={8}>
      <IBtn n="pause">Pause after this step</IBtn>
      <IBtn n="octagon-x" k="danger">Abort</IBtn>
    </Row>
  </Row>
  <Progress parts={[['fill', K.ok], ['fill', K.ok], ['fill', K.info], ['fill', K.line2], ['fill', K.line2]]} />
  <Row gap={18}>
    <Row gap={6}><Frame w={8} h={8} rounded={4} bg={K.ok} /><T s={12} c={K.text}>2 completed</T></Row>
    <Row gap={6}><Frame w={8} h={8} rounded={4} bg={K.info} /><T s={12} c={K.text}>1 running</T></Row>
    <Row gap={6}><Frame w={8} h={8} rounded={4} stroke={K.line2} /><T s={12} c={K.text}>1 pending</T></Row>
    <Row gap={6}><Frame w={8} h={8} rounded={4} bg={K.bad} /><T s={12} c={K.text}>0 failed</T></Row>
    <Row gap={6}><I n="shield-check" s={13} c={K.muted} /><T s={12} c={K.text}>2 / 7 checks verified</T></Row>
  </Row>
</Col>
//== ops
const Op = ({ i, n, title, inv, st, meta, children }) => {
  const m = { done: ['circle-check', K.ok], run: ['loader-circle', K.info], pend: ['circle-dashed', K.faint], fail: ['circle-x', K.bad] }[st]
  return <Row w="fill" gap={12} px={14} py={12} items="start" strokeWeights={{ bottom: 1 }} stroke={K.line} {...(st === 'run' ? { bg: K.infoBg } : {})}>
    <I n={m[0]} s={16} c={m[1]} />
    <Col w="fill" gap={4}>
      <Row w="fill" justify="between"><Row gap={8}><T mono s={11} c={K.faint}>{i}</T><T s={13} wt={500} c={st === 'pend' ? K.muted : K.strong}>{title}</T></Row><T mono s={11} c={st === 'run' ? K.info : K.faint}>{meta}</T></Row>
      <Row gap={6}><I n="corner-down-right" s={12} c={K.faint} /><T mono s={11} c={K.muted}>{inv}</T>{n ? <T mono s={11} c={K.faint}>· undoes #{n}</T> : null}</Row>
      {children}
    </Col>
  </Row>
}
return <Col name="Recovery operations" w={500} h="fill" strokeWeights={{ right: 1 }} stroke={K.line}>
  <Row w="fill" h={36} px={14} justify="between" strokeWeights={{ bottom: 1 }} stroke={K.line}><Eyebrow>Inverse operations</Eyebrow><T s={11} c={K.faint}>runs newest → oldest</T></Row>
  <Op i="1" n="11" title="Abandon checkout session" inv="checkout.abandon(cs_91f…)" st="done" meta="0.4 s · verified" />
  <Op i="2" n="09" title="Shipping → Standard" inv="cart.shipping = standard" st="done" meta="2.9 s · verified">
    <Row gap={6}><I n="rotate-cw" s={11} c={K.warn} /><T s={11} c={K.warn}>Retried once — first call timed out (504)</T></Row>
  </Op>
  <Op i="3" n="08" title="Restore default address" inv="address.default = HQ; DELETE /addresses/5521" st="run" meta="2.1 s">
    <Col gap={4} pt={2}>
      <Row gap={6}><I n="check" s={12} c={K.ok} /><T s={12} c={K.text}>Default address set to HQ · 1 Market St</T></Row>
      <Row gap={6}><I n="loader-circle" s={12} c={K.info} /><T s={12} c={K.text}>Deleting saved address “Warehouse B” — waiting for Northwind</T></Row>
    </Col>
  </Op>
  <Op i="4" n="07" title="Paper quantity → 10" inv="PATCH /cart/items/8812 { qty: 10 }" st="pend" meta="queued" />
  <Op i="✓" title="Verify against C2" inv="re-read cart DOM + GET /api/cart · 7 fields" st="pend" meta="after step 4" />
  <Col w="fill" px={14} py={12} gap={8}>
    <Eyebrow>Verification progress</Eyebrow>
    <Row w="fill" gap={6} wrap rowGap={6}>
      {[['Checkout', 'ok'], ['Shipping', 'ok'], ['Deliver to', 'run'], ['Saved address', 'run'], ['Paper qty', 'pend'], ['Total', 'pend'], ['Coupon', 'pend']].map(([l, st]) =>
        <Chip t={st === 'ok' ? 'ok' : st === 'run' ? 'info' : 'neutral'} n={st === 'ok' ? 'check' : st === 'run' ? 'loader-circle' : 'circle-dashed'}>{l}</Chip>)}
    </Row>
  </Col>
</Col>
//== live
return <Col name="Live site during recovery" w="fill" h="fill" p={12} gap={8}>
  <Row w="fill" justify="between"><Row gap={8}><Chip t="ok" n="radio">live</Chip><T s={12} c={K.text}>northwind-supply.com/account/addresses</T></Row><T s={11} c={K.faint}>Time Machine is driving this browser · input locked</T></Row>
  <Col w="fill" h="fill" rounded={R.lg} overflow="hidden" stroke={K.info} strokeWidth={1.5} bg={K.sBg}>
    <Row w="fill" h={40} px={18} gap={8} strokeWeights={{ bottom: 1 }} stroke={K.sLine}><Frame w={16} h={16} rounded={4} bg={K.sAcc} /><T s={13} wt={700} c={K.sText}>Northwind Supply</T></Row>
    <Col w="fill" p={18} gap={10}>
      <T s={16} wt={700} c={K.sText}>Delivery addresses</T>
      {[['HQ · 1 Market St, San Francisco', 'Default', false], ['Warehouse B · 400 Bay Rd, Oakland', 'Deleting…', true]].map(([a, b, del]) =>
        <Row w="fill" p={12} gap={10} rounded={6} stroke={del ? '#7dd3fc' : K.sLine} strokeWidth={del ? 2 : 1} opacity={del ? 0.75 : 1}>
          <I n="map-pin" s={14} c={K.sMuted} /><T s={12} c={K.sText} w="fill">{a}</T>
          <Frame px={6} h={18} rounded={4} bg={del ? '#e0f2fe' : '#ecfdf5'} flex="row" items="center"><T s={10} wt={600} c={del ? '#0369a1' : K.sAcc}>{b}</T></Frame>
        </Row>)}
    </Col>
    <Frame w="fill" h="fill" />
    <Row w="fill" px={12} py={8} gap={8} bg={K.infoBg}><I n="mouse-pointer-2" s={12} c={K.info} /><T s={11} c={K.info}>Time Machine · DELETE /account/addresses/5521</T></Row>
  </Col>
</Col>
//== timeline
return <Timeline h={160} playhead={8} showAlt={false} recovering reverted={['09', '11']} nowLabel="RESTORING" />
