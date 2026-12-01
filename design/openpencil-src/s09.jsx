return <Screen name="09 — Partial recovery failure">
  <Frame name="slot:nav" w="fill" h={48} />
  <Row w="fill" h="fill" items="stretch">
    <Frame name="slot:side" w={300} h="fill" />
    <Col w="fill" h="fill">
      <Frame name="slot:head" w="fill" h="hug" />
      <Row w="fill" h="fill" items="stretch">
        <Frame name="slot:checks" w="fill" h="fill" />
        <Frame name="slot:options" w={400} h="fill" />
      </Row>
      <Frame name="slot:timeline" w="fill" h={160} />
    </Col>
  </Row>
</Screen>
//== nav
return <TopNav status="review" />
//== side
return <Sidebar sel="08" extra={null} actions={withState({
  '07': { s: 'reverted', tag: <Chip t="ok" n="check">reverted</Chip>, dim: true },
  '08': { s: 'fail', tag: <Chip t="bad" n="x">inverse failed</Chip> },
  '09': { s: 'reverted', tag: <Chip t="ok" n="check">reverted</Chip>, dim: true },
  '11': { s: 'reverted', tag: <Chip t="ok" n="check">reverted</Chip>, dim: true },
  '12': { dim: true, s: 'queued' }
})} />
//== head
return <Row name="Result header" w="fill" px={20} py={16} gap={14} justify="between" strokeWeights={{ bottom: 1 }} stroke={K.line} bg={K.warnBg}>
  <Row gap={14}>
    <Frame w={40} h={40} rounded={20} bg="#fbbf241f" stroke={K.warnLine} flex="row" justify="center" items="center"><I n="shield-alert" s={20} c={K.warn} /></Frame>
    <Col gap={3}>
      <Row gap={10}><T s={18} wt={600} c={K.strong} letterSpacing={-0.3}>Partially restored — needs attention</T><Pill t="Warn">Partially restored</Pill></Row>
      <T s={12} c={K.muted}>5 of 7 checks match C2 · 1 mismatch · 1 unverified · 3 of 4 inverse operations succeeded · agent stays paused</T>
    </Col>
  </Row>
  <Row gap={8}><IBtn n="file-down">Audit log</IBtn></Row>
</Row>
//== checks
return <Col name="Expected vs actual" w="fill" h="fill" p={20} gap={14} strokeWeights={{ right: 1 }} stroke={K.line}>
  <Row w="fill" justify="between"><Eyebrow>Expected vs actual state</Eyebrow><Row gap={10}><Chip t="ok" n="check">5 match</Chip><Chip t="bad" n="x">1 mismatch</Chip><Chip t="warn" n="circle-help">1 unverified</Chip></Row></Row>
  <Col w="fill" rounded={R.lg} stroke={K.line} overflow="hidden">
    <CheckHead />
    <CheckRow field="Saved address" exp="absent" act="Warehouse B (5521)" src="API" r="fail" />
    <CheckRow field="Loyalty points" exp="1,240" act="unreadable (403)" src="API" r="unv" />
    <CheckRow field="Paper qty" exp="10" act="10" src="DOM + API" />
    <CheckRow field="Shipping" exp="Standard · $0.00" act="Standard · $0.00" src="DOM" />
    <CheckRow field="Deliver to" exp="HQ · 1 Market St" act="HQ · 1 Market St" src="API" />
    <CheckRow field="Checkout" exp="no open session" act="no open session" src="API" />
    <CheckRow field="Cart total" exp="$454.65" act="$454.65" src="DOM + API" last />
  </Col>
  <Col w="fill" gap={8}>
    <Eyebrow c={K.bad}>Failed operation</Eyebrow>
    <Col w="fill" gap={8} p={12} rounded={R.lg} bg={K.badBg} stroke={K.badLine}>
      <Row w="fill" gap={8}><I n="circle-x" s={14} c={K.bad} /><T s={13} wt={500} c={K.strong} w="fill">Step 3 · delete saved address “Warehouse B” (undoes #08)</T><T mono s={11} c={K.bad}>409 Conflict</T></Row>
      <Col w="fill" p={10} rounded={R.md} bg={K.inset} stroke={K.line} gap={2}>
        <T mono s={11} c={K.muted}>DELETE /account/addresses/5521</T>
        <T mono s={11} c={K.bad}>{'{'} "error": "address_in_use", "quote": "Q-2291" {'}'}</T>
      </Col>
      <T s={12} c={K.text} w="fill" lineHeight={17}>Northwind attached the address to draft quote Q-2291 when checkout opened. The default address was restored; the saved entry remains.</T>
    </Col>
  </Col>
</Col>
//== options
const Opt = ({ n, title, children, k = 'secondary', badge = null }) => <Col w="fill" gap={6} p={12} rounded={R.lg} stroke={k === 'primary' ? K.line2 : K.line} {...(k === 'primary' ? { bg: K.hover } : { bg: K.panel })}>
  <Row w="fill" gap={8}><I n={n} s={14} c={K.strong} /><T s={13} wt={500} c={K.strong} w="fill">{title}</T>{badge}</Row>
  <T s={12} c={K.muted} w="fill" lineHeight={17}>{children}</T>
</Col>
return <Col name="Recovery options" w={400} h="fill" p={20} gap={10} bg={K.side}>
  <Eyebrow>Recovery options</Eyebrow>
  <Opt n="list-restart" title="Delete draft quote, then retry step 3" k="primary" badge={<Chip t="ok">recommended</Chip>}>Q-2291 was created by the abandoned checkout. Removing it frees the address. Preview before running.</Opt>
  <Opt n="rotate-cw" title="Retry step 3 as is">Same request. Likely to fail again while Q-2291 exists.</Opt>
  <Opt n="mouse-pointer-click" title="Fix it yourself in the live browser">Time Machine hands you the browser, then re-runs the 2 open checks.</Opt>
  <Opt n="check-check" title="Accept discrepancy">Keeps “Warehouse B” saved. Recorded in the audit log as an accepted difference.</Opt>
  <Frame w="fill" h="fill" />
  <Row w="fill" gap={8} p={10} rounded={R.md} stroke={K.line} items="start">
    <I n="circle-help" s={13} c={K.warn} />
    <T s={11} c={K.muted} w="fill" lineHeight={16}>Loyalty points could not be read (403). Unverified is not the same as restored — reconnect the account to check it.</T>
  </Row>
</Col>
//== timeline
return <Timeline h={160} playhead={5} showAlt={false} reverted={['07', '09', '11']} nowLabel="C2 · PARTIAL" />
