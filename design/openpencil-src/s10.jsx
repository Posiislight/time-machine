return <Screen name="10 — Irreversible action warning">
  <Frame name="slot:nav" w="fill" h={48} />
  <Row w="fill" h="fill" items="stretch">
    <Frame name="slot:side" w={300} h="fill" />
    <Col w="fill" h="fill">
      <Frame name="slot:browser" w="fill" h="fill" />
      <Frame name="slot:timeline" w="fill" h={208} />
    </Col>
  </Row>
  <Scrim o={0.7} />
  <Modal name="Irreversible action dialog" w={1040} h={820} x={200} y={40}>
    <Frame name="slot:head" w="fill" h="hug" />
    <Row w="fill" h="fill" items="stretch">
      <Frame name="slot:left" w="fill" h="fill" />
      <Frame name="slot:right" w={450} h="fill" />
    </Row>
    <Frame name="slot:foot" w="fill" h="hug" />
  </Modal>
</Screen>
//== nav
return <TopNav status="paused" />
//== side
return <Sidebar sel="12" actions={withState({
  '11': { time: '09:43:05' }, '12': { s: 'done', time: '09:43:21', title: 'Place order · $2,696.38', tag: <Chip t="bad" n="lock">cannot undo</Chip> }
})} />
//== browser
return <BrowserPane mode="live" agent="paused" site={<Col w="fill" h="fill" bg={K.sBg} p={28} gap={8}><T s={20} wt={700} c={K.sText}>Thank you — order placed</T><T s={13} c={K.sMuted}>Order NW-48213 · confirmation sent to procurement@acme.co</T></Col>} />
//== timeline
return <Timeline playhead={12} sel="12" />
//== head
return <Row w="fill" px={24} py={18} gap={14} items="start" justify="between" bg={K.badBg} strokeWeights={{ bottom: 1 }} stroke={K.badLine}>
  <Row gap={14} items="start">
    <Frame w={40} h={40} rounded={20} bg="#f871711f" stroke={K.badLine} flex="row" justify="center" items="center"><I n="lock" s={19} c={K.bad} /></Frame>
    <Col gap={3}>
      <Row gap={10}><T s={20} wt={600} c={K.strong} letterSpacing={-0.4}>This action can’t be undone</T><Chip t="bad" n="lock">Irreversible</Chip></Row>
      <T s={12} c={K.muted}>#12 Place order · 09:43:21 · Northwind Supply · real purchase on the Acme corporate card</T>
    </Col>
  </Row>
  <IconBtn n="x" />
</Row>
//== left
return <Col w="fill" h="fill" p={24} gap={16} strokeWeights={{ right: 1 }} stroke={K.line}>
  <Col w="fill" gap={8}><Eyebrow>What happened</Eyebrow>
    <Col w="fill" rounded={R.lg} stroke={K.line} overflow="hidden">
      <DiffRow fw={120} py={7} field="Order" before="none" after="NW-48213" t="bad" />
      <DiffRow fw={120} py={7} field="Charge" before="$0.00" after="$2,696.38" t="bad" />
      <DiffRow fw={120} py={7} field="Card" before="—" after="Visa ··4417" t="bad" />
      <DiffRow fw={120} py={7} field="Ship to" before="—" after="Warehouse B" t="bad" />
      <DiffRow fw={120} py={7} field="Email" before="—" after="sent to procurement@" t="bad" />
    </Col>
  </Col>
  <Col w="fill" gap={8}><Eyebrow>Why it can’t be reversed</Eyebrow>
    <T s={13} c={K.text} w="fill" lineHeight={19}>Northwind charged the card and confirmed the order. Their API has no endpoint to void a confirmed order, and the confirmation email has already left your mail server.</T>
  </Col>
  <Col w="fill" gap={8}><Eyebrow>What stays true even after a compensating action</Eyebrow>
    <Col w="fill" gap={7}>
      {['The order and the charge remain in Northwind’s records', 'The confirmation email stays in the recipient’s inbox', 'A refund, if granted, is a separate transaction'].map(t => <Row w="fill" gap={8} items="start"><I n="minus" s={13} c={K.bad} /><T s={12} c={K.text} w="fill">{t}</T></Row>)}
    </Col>
  </Col>
  <Banner t="warn" n="triangle-alert" title="The agent is paused.">Resuming it will not repeat this purchase — it stays on the list of side effects Time Machine never replays.</Banner>
</Col>
//== right
const Step = ({ i, title, sub, on = false, last = false }) => <Row w="fill" gap={10} items="start">
  <Col w={20} items="center" h="fill"><Frame w={20} h={20} rounded={10} stroke={on ? K.warn : K.line2} bg={on ? K.warnBg : K.bg} flex="row" justify="center" items="center"><T mono s={10} c={on ? K.warn : K.muted}>{i}</T></Frame>{last ? null : <Frame w={1} h="fill" bg={K.line} />}</Col>
  <Col w="fill" gap={1} pb={last ? 0 : 10}><T s={12} wt={500} c={on ? K.strong : K.text}>{title}</T><T s={11} c={K.muted} w="fill">{sub}</T></Col>
</Row>
return <Col w={450} h="fill" p={24} gap={14} bg={K.side}>
  <Eyebrow c={K.warn}>Compensating action · not a reversal</Eyebrow>
  <Row w="fill" gap={0} rounded={R.lg} stroke={K.line} overflow="hidden">
    <Col w="fill" gap={3} p={12} strokeWeights={{ right: 1 }} stroke={K.line}><Row gap={6}><I n="undo-2" s={13} c={K.ok} /><T s={12} wt={600} c={K.strong}>Reversal</T></Row><T s={11} c={K.muted} w="fill">Restores the earlier state. Not available here.</T></Col>
    <Col w="fill" gap={3} p={12} bg={K.warnBg}><Row gap={6}><I n="repeat" s={13} c={K.warn} /><T s={12} wt={600} c={K.strong}>Compensation</T></Row><T s={11} c={K.muted} w="fill">A new action that offsets the effect. History keeps both.</T></Col>
  </Row>
  <Col w="fill" gap={8} p={12} rounded={R.lg} stroke={K.warnLine} strokeDash={[4, 3]} bg={K.panel}>
    <Row w="fill" justify="between"><Row gap={6}><I n="repeat" s={14} c={K.warn} /><T s={13} wt={600} c={K.strong}>Request order cancellation + refund</T></Row><Chip t="warn" n="triangle-alert">may be refused</Chip></Row>
    <T s={12} c={K.text} w="fill" lineHeight={17}>Files a cancellation request with Northwind support. They can refuse once the order is dispatched (est. 14:00 today). Refund to Visa ··4417 takes 5–7 days.</T>
    <Row gap={14}><Col gap={1}><T s={11} c={K.faint}>Expected recovery</T><T mono s={12} c={K.text}>$2,696.38</T></Col><Col gap={1}><T s={11} c={K.faint}>Verification</T><T s={12} c={K.text}>order status = cancelled</T></Col></Row>
  </Col>
  <Col w="fill" gap={8}><Eyebrow>Separate approval workflow</Eyebrow>
    <Col w="fill">
      <Step i="1" title="Propose" sub="Time Machine drafts the request · you review the text" on />
      <Step i="2" title="Approve" sub="Needs sign-off from a finance approver at Acme — not the agent, not this session" />
      <Step i="3" title="Execute" sub="Sent from Time Machine, logged as a compensation, not a rollback" />
      <Step i="4" title="Verify" sub="Order status and refund are checked; result may stay ‘pending’ for days" last />
    </Col>
  </Col>
</Col>
//== foot
return <Row w="fill" px={24} h={64} justify="between" strokeWeights={{ top: 1 }} stroke={K.line}>
  <Row gap={8}><I n="file-text" s={14} c={K.faint} /><T s={12} c={K.muted}>Recorded in the audit log whichever you choose</T></Row>
  <Row gap={8}><Btn k="Ghost">Close</Btn><Btn k="Secondary">Acknowledge, no compensation</Btn><IBtn n="send" k="primary">Send request for approval</IBtn></Row>
</Row>
