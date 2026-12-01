return <Screen name="05 — Branch comparison">
  <Frame name="slot:nav" w="fill" h={48} />
  <Frame name="slot:bar" w="fill" h="hug" />
  <Row w="fill" h="fill" items="stretch">
    <Frame name="slot:left" w="fill" h="fill" />
    <Frame name="slot:right" w="fill" h="fill" />
  </Row>
  <Frame name="slot:foot" w="fill" h="hug" />
</Screen>
//== nav
return <TopNav status="paused" />
//== bar
return <Col w="fill" px={20} pt={14} pb={14} gap={12} strokeWeights={{ bottom: 1 }} stroke={K.line} bg={K.side}>
  <Row w="fill" justify="between">
    <Row gap={10}><T s={16} wt={600} c={K.strong} letterSpacing={-0.2}>Compare branch outcomes</T><T s={12} c={K.muted}>Both branches fork from C2 · 09:41:51</T></Row>
    <Row gap={8}><Row gap={6}><T s={12} c={K.muted}>Show</T><Row gap={2} p={2} rounded={R.md} bg={K.bg} stroke={K.line}><Row px={8} h={22} rounded={R.sm} bg={K.hover} stroke={K.line2}><T s={11} wt={500} c={K.strong}>Differences</T></Row><Row px={8} h={22}><T s={11} wt={500} c={K.muted}>Everything</T></Row></Row></Row><IconBtn n="x" /></Row>
  </Row>
  <Row w="fill" gap={12}>
    <Row w="fill" h={36} px={12} gap={8} rounded={R.lg} bg={K.panel} stroke={K.line2}><I n="git-branch" s={13} c={K.bM} /><T mono s={13} wt={600} c={K.strong}>main</T><Pill t="Info">Active</Pill><Frame w="fill" /><T s={11} c={K.faint}>baseline</T><I n="chevrons-up-down" s={12} /></Row>
    <Frame w={28} h={36} flex="row" justify="center" items="center"><I n="arrow-left-right" s={14} c={K.faint} /></Frame>
    <Row w="fill" h={36} px={12} gap={8} rounded={R.lg} bg={K.panel} stroke={K.line2}><I n="git-branch" s={13} c={K.muted} /><T mono s={13} wt={600} c={K.strong}>fix-paper-qty</T><Pill t="Neutral">Completed</Pill><Frame w="fill" /><T s={11} c={K.faint}>compared</T><I n="chevrons-up-down" s={12} /></Row>
  </Row>
</Col>
//== left
return <Col name="Branch A · main" w="fill" h="fill" p={20} gap={14} strokeWeights={{ right: 1 }} stroke={K.line}>
  <Frame name="slot:l-out" w="fill" h="hug" />
</Col>
//== l-out
return <Col w="fill" gap={14}>
  <Banner t="bad" n="circle-x" title="Outcome: stopped at checkout with the wrong quantity">100 boxes of paper in the cart · next-day shipping · address changed to Warehouse B. Not purchased.</Banner>
  <Row w="fill" rounded={R.lg} stroke={K.line}><Stat v="11" l="actions" /><Div v /><Stat v="1" l="failed" t="bad" /><Div v /><Stat v="1" l="irreversible" t="bad" /><Div v /><Stat v="2m 03s" l="duration" /></Row>
  <Col w="fill" gap={6}><Eyebrow>Final cart state · changes vs C2</Eyebrow>
    <Col w="fill" rounded={R.lg} stroke={K.line} overflow="hidden">
      <DiffRow fw={100} py={7} field="Paper qty" before="10" after="100" t="bad" />
      <DiffRow fw={100} py={7} field="Shipping" before="Standard" after="Next-day" t="warn" />
      <DiffRow fw={100} py={7} field="Deliver to" before="HQ" after="Warehouse B" t="warn" />
      <DiffRow fw={100} py={7} field="Total" before="$454.65" after="$2,696.38" t="bad" />
    </Col>
  </Col>
  <Col w="fill" gap={6}><Eyebrow>Verification</Eyebrow>
    <Row gap={8}><I n="circle-alert" s={13} c={K.warn} /><T s={12} c={K.text}>Not verified — rewind not applied on this branch</T></Row>
  </Col>
  <Col w="fill" gap={6}><Eyebrow>Irreversible side effects</Eyebrow>
    <Row w="fill" gap={8} p={10} rounded={R.md} bg={K.badBg} stroke={K.badLine}><I n="mail-warning" s={14} c={K.bad} /><T s={12} c={K.text} w="fill">Address-change email sent to procurement@acme.co</T></Row>
  </Col>
  <Col w="fill" gap={6}><Eyebrow>Actions after C2 · 6 on this branch</Eyebrow>
    <Col w="fill" rounded={R.lg} stroke={K.line} overflow="hidden">
      <Row w="fill" gap={8} px={10} py={7} strokeWeights={{ bottom: 1 }} stroke={K.line}><T mono s={12} c={K.faint}>#07</T><T s={12} c={K.text} w="fill">Paper 10 → 100</T><Rev r="rev" /></Row>
      <Row w="fill" gap={8} px={10} py={7} strokeWeights={{ bottom: 1 }} stroke={K.line}><T mono s={12} c={K.faint}>#08</T><T s={12} c={K.text} w="fill">Address → Warehouse B</T><Rev r="cond" /></Row>
      <Row w="fill" gap={8} px={10} py={7}><T mono s={12} c={K.faint}>#10</T><T s={12} c={K.text} w="fill">Validate corporate card</T><Chip t="bad" n="x">failed</Chip></Row>
    </Col>
  </Col>
  <Shot label="Final screenshot" sub="09:43:05" t="bad" variant="100" h={78} />
</Col>
//== right
return <Col name="Branch B · fix-paper-qty" w="fill" h="fill" p={20} gap={14}>
  <Frame name="slot:r-out" w="fill" h="hug" />
</Col>
//== r-out
return <Col w="fill" gap={14}>
  <Banner t="ok" n="shield-check" title="Outcome: order ready with the intended quantity">10 boxes of paper · standard shipping to HQ · coupon applied. Stopped before placing the order, awaiting approval.</Banner>
  <Row w="fill" rounded={R.lg} stroke={K.line}><Stat v="9" l="actions" /><Div v /><Stat v="0" l="failed" t="ok" /><Div v /><Stat v="0" l="irreversible" t="ok" /><Div v /><Stat v="1m 41s" l="duration" t="ok" /></Row>
  <Col w="fill" gap={6}><Eyebrow>Final cart state · changes vs main</Eyebrow>
    <Col w="fill" rounded={R.lg} stroke={K.line} overflow="hidden">
      <DiffRow fw={100} py={7} field="Paper qty" before="100" after="10" t="ok" />
      <DiffRow fw={100} py={7} field="Shipping" before="Next-day" after="Standard" t="ok" />
      <DiffRow fw={100} py={7} field="Deliver to" before="Warehouse B" after="HQ" t="ok" />
      <DiffRow fw={100} py={7} field="Total" before="$2,696.38" after="$454.65" t="ok" />
    </Col>
  </Col>
  <Col w="fill" gap={6}><Eyebrow>Verification</Eyebrow>
    <Row gap={8}><I n="shield-check" s={13} c={K.ok} /><T s={12} c={K.text}>7 of 7 checks match the intended state</T></Row>
  </Col>
  <Col w="fill" gap={6}><Eyebrow>Actions: +2 added · −4 removed vs main</Eyebrow>
    <Col w="fill" rounded={R.lg} stroke={K.line} overflow="hidden">
      <Row w="fill" gap={8} px={10} py={7} bg="#4ade800d" strokeWeights={{ bottom: 1 }} stroke={K.line}><T mono s={12} c={K.ok}>+</T><T s={12} c={K.text} w="fill">Ask: confirm 10 boxes</T><Rev r="ro" /></Row>
      <Row w="fill" gap={8} px={10} py={7} bg="#4ade800d" strokeWeights={{ bottom: 1 }} stroke={K.line}><T mono s={12} c={K.ok}>+</T><T s={12} c={K.text} w="fill">Keep delivery at HQ</T><Rev r="rev" /></Row>
      <Row w="fill" gap={8} px={10} py={7} bg="#f871710d"><T mono s={12} c={K.bad}>−</T><T s={12} c={K.muted} w="fill" textDecoration="strikethrough">#07 Paper 10 → 100 · #08 address · #09 shipping</T></Row>
    </Col>
  </Col>
  <Shot label="Final screenshot" sub="09:44:48" t="ok" h={78} />
</Col>
//== foot
return <Row w="fill" px={20} h={56} justify="between" strokeWeights={{ top: 1 }} stroke={K.line} bg={K.side}>
  <Row gap={8}><I n="chevron-down" s={14} c={K.muted} /><T s={12} c={K.muted}>Technical details · raw event diff (11 vs 9 events)</T></Row>
  <Row gap={8}><Btn k="Ghost">Close</Btn><IBtn n="git-branch">Switch view to fix-paper-qty</IBtn></Row>
</Row>
