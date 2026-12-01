return <Screen name="08 — Verified recovery result">
  <Frame name="slot:nav" w="fill" h={48} />
  <Row w="fill" h="fill" items="stretch">
    <Frame name="slot:side" w={300} h="fill" />
    <Col w="fill" h="fill">
      <Frame name="slot:head" w="fill" h="hug" />
      <Row w="fill" h="fill" items="stretch">
        <Frame name="slot:checks" w="fill" h="fill" />
        <Frame name="slot:evidence" w={400} h="fill" />
      </Row>
      <Frame name="slot:timeline" w="fill" h={160} />
    </Col>
  </Row>
</Screen>
//== nav
return <TopNav status="paused" />
//== side
return <Sidebar sel="05" extra={null} actions={withState({
  '07': { s: 'reverted', tag: <Chip t="ok" n="check">reverted</Chip>, dim: true },
  '08': { s: 'reverted', tag: <Chip t="ok" n="check">reverted</Chip>, dim: true },
  '09': { s: 'reverted', tag: <Chip t="ok" n="check">reverted</Chip>, dim: true },
  '11': { s: 'reverted', tag: <Chip t="ok" n="check">reverted</Chip>, dim: true },
  '06': { tag: <Chip t="neutral">kept</Chip> },
  '12': { dim: true, s: 'queued' }
})} />
//== head
return <Row name="Result header" w="fill" px={20} py={16} gap={14} justify="between" strokeWeights={{ bottom: 1 }} stroke={K.line} bg={K.okBg}>
  <Row gap={14}>
    <Frame w={40} h={40} rounded={20} bg="#4ade8022" stroke={K.okLine} flex="row" justify="center" items="center"><I n="shield-check" s={20} c={K.ok} /></Frame>
    <Col gap={3}>
      <Row gap={10}><T s={18} wt={600} c={K.strong} letterSpacing={-0.3}>Restored to C2 — verified</T><Pill t="Ok">Successfully restored</Pill></Row>
      <T s={12} c={K.muted}>7 of 7 checks match C2 · 4 inverse operations · finished 09:45:12 · 11.4 s · run rcv_2f81</T>
    </Col>
  </Row>
  <Row gap={8}>
    <IBtn n="file-down">Audit log</IBtn>
    <IBtn n="git-branch">Continue on fix-paper-qty</IBtn>
    <IBtn n="play" k="primary">Resume agent on main</IBtn>
  </Row>
</Row>
//== checks
return <Col name="Expected vs actual" w="fill" h="fill" p={20} gap={14} strokeWeights={{ right: 1 }} stroke={K.line}>
  <Row w="fill" justify="between"><Eyebrow>Expected vs actual state</Eyebrow><T s={11} c={K.faint}>read back from the live site after the last inverse</T></Row>
  <Col w="fill" rounded={R.lg} stroke={K.line} overflow="hidden">
    <CheckHead />
    <CheckRow field="Paper qty" exp="10" act="10" src="DOM + API" />
    <CheckRow field="Shipping" exp="Standard · $0.00" act="Standard · $0.00" src="DOM" />
    <CheckRow field="Deliver to" exp="HQ · 1 Market St" act="HQ · 1 Market St" src="API" />
    <CheckRow field="Saved address" exp="absent" act="absent" src="API" />
    <CheckRow field="Checkout" exp="no open session" act="no open session" src="API" />
    <CheckRow field="Cart total" exp="$454.65" act="$454.65" src="DOM + API" />
    <CheckRow field="Coupon" exp="OFFICE15" act="OFFICE15" src="DOM" last />
  </Col>
  <Col w="fill" gap={8}>
    <Eyebrow>Outside the restore scope</Eyebrow>
    <Row w="fill" gap={10} px={12} py={10} rounded={R.lg} stroke={K.line} items="start">
      <I n="mail-warning" s={14} c={K.bad} />
      <Col w="fill" gap={2}><T s={12} wt={500} c={K.text}>Address-change email from #08 is still in procurement@acme.co’s inbox</T><T s={11} c={K.muted}>Irreversible — acknowledged before rollback. Not counted as a discrepancy.</T></Col>
      <T s={11} c={K.info}>Details</T>
    </Row>
    <Row w="fill" gap={10} px={12} py={10} rounded={R.lg} stroke={K.line}>
      <I n="circle-check" s={14} c={K.muted} />
      <T s={12} c={K.text} w="fill">#06 “Remove ergonomic chair” was kept and re-verified on top of C2</T>
    </Row>
  </Col>
</Col>
//== evidence
return <Col name="Verification evidence" w={400} h="fill" p={20} gap={14} bg={K.side}>
  <Row w="fill" justify="between"><Eyebrow>Evidence</Eyebrow><T s={11} c={K.info}>Open full diff</T></Row>
  <Row w="fill" gap={10}>
    <Shot label="C2 snapshot" sub="09:41:51" t="info" />
    <Shot label="Live now" sub="09:45:12" t="ok" />
  </Row>
  <Col w="fill" gap={6} p={12} rounded={R.lg} bg={K.panel} stroke={K.line}>
    <Row gap={6}><I n="check" s={12} c={K.ok} /><T s={12} c={K.text}>Visual diff 0.4% — timestamp and promo banner only</T></Row>
    <Row gap={6}><I n="check" s={12} c={K.ok} /><T s={12} c={K.text}>Cart DOM hash matches C2 (masked dynamic nodes)</T></Row>
    <Row gap={6}><I n="check" s={12} c={K.ok} /><T s={12} c={K.text}>GET /api/cart equals C2 response on 7 fields</T></Row>
  </Col>
  <T s={11} c={K.faint} w="fill" lineHeight={16}>A rollback is only labelled restored when every check was read back from the live site. Checks that can’t be read are reported as unverified.</T>
</Col>
//== timeline
return <Timeline h={160} playhead={5} showAlt={false} reverted={['07', '08', '09', '11']} nowLabel="C2 · VERIFIED" />
