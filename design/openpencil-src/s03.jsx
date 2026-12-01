return <Screen name="03 — Rollback preview">
  <Frame name="slot:nav" w="fill" h={48} />
  <Row w="fill" h="fill" items="stretch">
    <Frame name="slot:side" w={300} h="fill" />
    <Col w="fill" h="fill">
      <Frame name="slot:browser" w="fill" h="fill" />
      <Frame name="slot:timeline" w="fill" h={208} />
    </Col>
  </Row>
  <Scrim o={0.66} />
  <Modal name="Rollback preview (dry run)">
    <Frame name="slot:mhead" w="fill" h="hug" />
    <Row w="fill" h="fill" items="stretch">
      <Frame name="slot:mleft" w="fill" h="fill" />
      <Frame name="slot:mright" w={430} h="fill" />
    </Row>
    <Frame name="slot:mfoot" w="fill" h="hug" />
  </Modal>
</Screen>
//== nav
return <TopNav status="paused" />
//== side
return <Sidebar sel="05" />
//== browser
return <BrowserPane mode="live" agent="paused" />
//== timeline
return <Timeline playhead={11} sel="05" preview={[4, 10, 'rewind range · 6 actions']} />
//== mhead
return <Col w="fill" px={24} pt={20} pb={16} gap={14} strokeWeights={{ bottom: 1 }} stroke={K.line}>
  <Row w="fill" justify="between" items="start">
    <Col gap={6}>
      <Row gap={8}><Eyebrow>Rollback preview</Eyebrow><Chip t="info" n="flask-conical">Dry run</Chip></Row>
      <Row gap={10}><Frame w={12} h={12} rotate={45} stroke={K.info} strokeWidth={2} /><T s={20} wt={600} c={K.strong} letterSpacing={-0.4}>Rewind main to checkpoint C2</T></Row>
      <T s={12} c={K.muted}>C2 · after #05 “Apply coupon OFFICE15” · 09:41:51 · Northwind Supply</T>
    </Col>
    <Row gap={10}>
      <Row name="Rollback mode" gap={2} p={2} rounded={R.lg} bg={K.bg} stroke={K.line}>
        <Row gap={6} px={10} h={28} rounded={R.md} bg={K.hover} stroke={K.line2}><I n="history" s={13} c={K.strong} /><T s={12} wt={500} c={K.strong}>Rewind timeline</T></Row>
        <Row gap={6} px={10} h={28} rounded={R.md}><I n="list-checks" s={13} c={K.faint} /><T s={12} wt={500} c={K.muted}>Selective rollback</T></Row>
      </Row>
      <IconBtn n="x" />
    </Row>
  </Row>
  <Banner t="info" n="eye" title="Nothing has been executed yet.">This plan is computed from recorded snapshots. Northwind Supply stays exactly as it is until you confirm — the agent stays paused either way.</Banner>
  <Row w="fill" rounded={R.lg} stroke={K.line} bg={K.bg}>
    <Stat v="6" l="actions after C2" /><Div v /><Stat v="4" l="will be reversed" t="ok" /><Div v /><Stat v="2" l="stay unchanged" /><Div v /><Stat v="1" l="conditional inverse" t="warn" /><Div v /><Stat v="1" l="irreversible side effect" t="bad" />
  </Row>
</Col>
//== mleft
return <Col w="fill" h="fill" px={24} py={16} gap={14} strokeWeights={{ right: 1 }} stroke={K.line}>
  <Col w="fill" gap={10}>
    <Row w="fill" justify="between"><Eyebrow>Will be reversed · runs in this order</Eyebrow><Row gap={6}><Frame w={14} h={14} rounded={3} bg={K.strong} flex="row" justify="center" items="center"><I n="check" s={11} c={K.inv} /></Frame><T s={12} c={K.text}>Keep independent actions</T></Row></Row>
    <Col w="fill" gap={0}>
      <PlanItem i="1" n="11" title="Proceed to checkout" inverse="checkout.abandon(session cs_91f…)" chip="Verified inverse" />
      <PlanItem i="2" n="09" title="Next-day shipping (+$24.00)" inverse="cart.shipping = standard" chip="Verified inverse" dep="Dependent — priced from the quantity set in #07" t="ok" />
      <PlanItem i="3" n="08" title="Delivery address → Warehouse B" inverse="address.default = HQ; DELETE /addresses/5521" chip="Conditional" t="warn" dep="Delete may be refused if a quote references this address. Restoring the default will still succeed." />
      <PlanItem i="4" n="07" title="Paper quantity 10 → 100" inverse="PATCH /cart/items/8812 { qty: 10 }" chip="Verified inverse" last />
    </Col>
  </Col>
  <Col w="fill" gap={8}>
    <Eyebrow>Stays unchanged</Eyebrow>
    <Col w="fill" rounded={R.lg} stroke={K.line}>
      <Row w="fill" gap={10} px={12} py={9} strokeWeights={{ bottom: 1 }} stroke={K.line}><I n="circle-check" s={14} c={K.muted} /><T mono s={11} c={K.faint}>#06</T><T s={13} c={K.text} w="fill">Remove “Ergonomic mesh chair”</T><T s={11} c={K.muted}>independent · replayed onto C2</T></Row>
      <Row w="fill" gap={10} px={12} py={9}><I n="circle-check" s={14} c={K.muted} /><T mono s={11} c={K.faint}>#10</T><T s={13} c={K.text} w="fill">Validate corporate card</T><T s={11} c={K.muted}>read-only · no state to undo</T></Row>
    </Col>
  </Col>
  <Col w="fill" gap={8}>
    <Eyebrow c={K.bad}>Irreversible external side effect</Eyebrow>
    <Row w="fill" gap={10} p={12} rounded={R.lg} bg={K.badBg} stroke={K.badLine} items="start">
      <I n="mail-warning" s={15} c={K.bad} />
      <Col w="fill" gap={3}>
        <T s={13} wt={500} c={K.strong}>Northwind emailed “Your delivery address changed” to procurement@acme.co</T>
        <T s={12} c={K.muted} w="fill">Triggered by #08 at 09:42:31. A rollback cannot recall it — the message stays in the recipient’s inbox.</T>
      </Col>
    </Row>
  </Col>
</Col>
//== mright
return <Col w={430} h="fill" px={20} py={16} gap={12} bg={K.side}>
  <Row w="fill" justify="between"><Eyebrow>Expected state after rollback</Eyebrow><Row gap={4}><T s={11} c={K.muted}>Show unchanged</T><Frame w={24} h={14} rounded={7} bg={K.strong}><Frame position="absolute" x={12} y={2} w={10} h={10} rounded={5} bg={K.inv} /></Frame></Row></Row>
  <Col w="fill" rounded={R.lg} stroke={K.line} overflow="hidden">
    <Row w="fill" bg={K.raised} strokeWeights={{ bottom: 1 }} stroke={K.line}>
      <Row w={96} px={10} py={6}><T s={11} c={K.faint}>Field</T></Row><Row w="fill" px={10} py={6}><T s={11} c={K.faint}>Now (live)</T></Row><Frame w={20} h={1} /><Row w="fill" px={10} py={6}><T s={11} c={K.faint}>After rollback</T></Row>
    </Row>
    <DiffRow fw={96} py={7} field="Paper qty" before="100" after="10" t="ok" />
    <DiffRow fw={96} py={7} field="Shipping" before="Next-day" after="Standard" t="ok" />
    <DiffRow fw={96} py={7} field="Deliver to" before="Warehouse B" after="HQ" t="warn" />
    <DiffRow fw={96} py={7} field="Saved addr." before="5521" after="removed?" t="warn" />
    <DiffRow fw={96} py={7} field="Checkout" before="open" after="abandoned" t="ok" />
    <DiffRow fw={96} py={7} field="Total" before="$2,696.38" after="$454.65" t="ok" />
    <DiffRow fw={96} py={7} field="Coupon" before="OFFICE15" after="OFFICE15" />
    <DiffRow fw={96} py={7} field="Chair" before="removed" after="removed" />
    <DiffRow fw={96} py={7} field="Toner qty" before="2" after="2" />
  </Col>
  <Row w="fill" gap={12}>
    <Row gap={5}><Frame w={8} h={8} rounded={2} bg={K.ok} /><T s={11} c={K.muted}>verified recoverable</T></Row>
    <Row gap={5}><Frame w={8} h={8} rounded={2} bg={K.warn} /><T s={11} c={K.muted}>conditional</T></Row>
    <Row gap={5}><Frame w={8} h={8} rounded={2} bg={K.line2} /><T s={11} c={K.muted}>unchanged</T></Row>
  </Row>
  <Col w="fill" gap={8}>
    <Eyebrow>Verification after rollback</Eyebrow>
    <T s={12} c={K.muted} w="fill" lineHeight={17}>Time Machine re-reads the cart page and API after the last inverse and compares 7 fields against C2. Anything it can’t read is reported as unverified — never as restored.</T>
  </Col>
</Col>
//== mfoot
return <Row w="fill" px={24} h={64} justify="between" strokeWeights={{ top: 1 }} stroke={K.line} bg={K.panel}>
  <Row gap={8}><I n="timer" s={14} c={K.faint} /><T s={12} c={K.muted}>4 inverse operations · ~9 s · agent stays paused until you resume</T></Row>
  <Row gap={8}>
    <Btn k="Ghost">Cancel</Btn>
    <IBtn n="git-branch-plus">Rewind & create branch</IBtn>
    <IBtn n="history" k="primary">Confirm rollback</IBtn>
  </Row>
</Row>
