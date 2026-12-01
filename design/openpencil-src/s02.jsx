return <Screen name="02 — Action inspector">
  <Frame name="slot:nav" w="fill" h={48} />
  <Row w="fill" h="fill" items="stretch">
    <Frame name="slot:side" w={300} h="fill" />
    <Col w="fill" h="fill">
      <Frame name="slot:browser" w="fill" h="fill" />
      <Frame name="slot:timeline" w="fill" h={208} />
    </Col>
    <Frame name="slot:inspector" w={380} h="fill" />
  </Row>
</Screen>
//== nav
return <TopNav status="paused" />
//== side
return <Sidebar sel="07" />
//== browser
return <BrowserPane mode="hist" agent="paused" snap="after #07 · 09:42:19" site={<StorePage variant="live" narrow />} overlay={
  <Frame position="absolute" x={320} y={138} w={72} h={40} rounded={6} stroke={K.info} strokeWidth={2}>
    <Frame position="absolute" x={-40} y={46} flex="row" items="center" gap={5} px={6} h={20} rounded={4} bg={K.info}><I n="crosshair" s={11} c={K.inv} /><T s={11} wt={600} c={K.inv}>#07 changed this field · 10 → 100</T></Frame>
  </Frame>} />
//== timeline
return <Timeline playhead={11} sel="07" step={52} x0={118} compact />
//== inspector
const Dep = ({ n, title, rel, t = 'neutral' }) => <Row w="fill" gap={8} py={3}>
  <T mono s={11} c={K.faint} w={22}>{n ? '#' + n : '—'}</T>
  <T s={12} c={K.text} w="fill" truncate maxLines={1}>{title}</T>
  <Chip t={t}>{rel}</Chip>
</Row>
const Act = ({ n, children, dis = false, k = 'secondary' }) => <Row w="fill" h={32} px={10} gap={8} rounded={R.md}
  {...(k === 'primary' ? { bg: K.strong } : { stroke: dis ? K.line : K.line2 })} opacity={dis ? 0.55 : 1}>
  <I n={n} s={14} c={k === 'primary' ? K.inv : dis ? K.faint : K.text} />
  <T s={12} wt={500} c={k === 'primary' ? K.inv : dis ? K.faint : K.text} w="fill">{children}</T>
</Row>
return <Frame name="Action inspector" w={380} h="fill" flex="col" bg={K.side} strokeWeights={{ left: 1 }} stroke={K.line}>
  <Col w="fill" px={16} pt={12} pb={0} gap={8}>
    <Row w="fill" justify="between"><Row gap={6}><Eyebrow>Action</Eyebrow><T mono s={11} c={K.muted}>#07 · act_8f21c</T></Row><Row gap={2}><IconBtn n="chevron-up" box={24} s={14} /><IconBtn n="chevron-down" box={24} s={14} /><IconBtn n="x" box={24} s={14} /></Row></Row>
    <T s={16} wt={600} c={K.strong} letterSpacing={-0.2}>Change paper quantity 10 → 100</T>
    <Row gap={6}><Chip mono>cart.update</Chip><Rev r="rev" /><Pill t="Warn">Flagged</Pill></Row>
    <Row gap={6}><I n="globe" s={12} c={K.faint} /><T s={12} c={K.muted}>Northwind Supply</T><T mono s={11} c={K.faint}>/cart · 09:42:18 · 1.2 s</T></Row>
    <Row w="fill" gap={0} strokeWeights={{ bottom: 1 }} stroke={K.line}><Tab on>Overview</Tab><Tab>Evidence</Tab><Tab>Raw event</Tab></Row>
  </Col>
  <Col w="fill" h="fill" px={16} overflow="hidden">
    <Frame name="slot:i1" w="fill" h="hug" />
    <Frame name="slot:i2" w="fill" h="hug" />
    <Frame name="slot:i3" w="fill" h="hug" />
  </Col>
  <Frame name="slot:ifoot" w="fill" h="hug" />
</Frame>
//== i1
const Dep = ({ n, title, rel, t = 'neutral' }) => <Row w="fill" gap={8} py={3}>
  <T mono s={11} c={K.faint} w={22}>{n ? '#' + n : '—'}</T>
  <T s={12} c={K.text} w="fill" truncate maxLines={1}>{title}</T>
  <Chip t={t}>{rel}</Chip>
</Row>
const Act = ({ n, children, dis = false, k = 'secondary' }) => <Row w="fill" h={32} px={10} gap={8} rounded={R.md}
  {...(k === 'primary' ? { bg: K.strong } : { stroke: dis ? K.line : K.line2 })} opacity={dis ? 0.55 : 1}>
  <I n={n} s={14} c={k === 'primary' ? K.inv : dis ? K.faint : K.text} />
  <T s={12} wt={500} c={k === 'primary' ? K.inv : dis ? K.faint : K.text} w="fill">{children}</T>
</Row>
return <Col w="fill" h="hug">
    <Section title="What happened" pt={12}>
      <T s={12} c={K.text} w="fill" lineHeight={18}>Raised A4 paper from 10 to 100 boxes. The instruction said 10 — the agent misread a “10 × 10 reams” promo banner.</T>
    </Section>
    <Section title="State before → after" right={<T s={11} c={K.info}>Compare states</T>}>
      <Col w="fill" rounded={R.md} stroke={K.line} overflow="hidden">
        <DiffRow fw={88} field="Paper qty" before="10" after="100" t="warn" />
        <DiffRow fw={88} field="Line total" before="$289.90" after="$2,899.00" t="warn" />
        <DiffRow fw={88} field="Cart total" before="$454.65" after="$2,672.38" t="warn" />
      </Col>
    </Section>
</Col>
//== i2
const Dep = ({ n, title, rel, t = 'neutral' }) => <Row w="fill" gap={8} py={3}>
  <T mono s={11} c={K.faint} w={22}>{n ? '#' + n : '—'}</T>
  <T s={12} c={K.text} w="fill" truncate maxLines={1}>{title}</T>
  <Chip t={t}>{rel}</Chip>
</Row>
const Act = ({ n, children, dis = false, k = 'secondary' }) => <Row w="fill" h={32} px={10} gap={8} rounded={R.md}
  {...(k === 'primary' ? { bg: K.strong } : { stroke: dis ? K.line : K.line2 })} opacity={dis ? 0.55 : 1}>
  <I n={n} s={14} c={k === 'primary' ? K.inv : dis ? K.faint : K.text} />
  <T s={12} wt={500} c={k === 'primary' ? K.inv : dis ? K.faint : K.text} w="fill">{children}</T>
</Row>
return <Col w="fill" h="hug">
    <Section title="Reversibility · inverse operation" right={<Row gap={4}><I n="shield-check" s={12} c={K.ok} /><T s={11} c={K.ok}>verified on this site</T></Row>}>
      <Col w="fill" p={10} gap={4} rounded={R.md} bg={K.inset} stroke={K.line}>
        <T mono s={11} c={K.strong}>PATCH /api/cart/items/8812  {'{'} qty: 10 {'}'}</T>
        <T s={11} c={K.faint}>Fallback: type 10 into the quantity field and blur</T>
      </Col>
    </Section>
    <Section title="Dependencies" gap={2}>
      <Dep n="03" title="Add A4 Copy Paper × 10" rel="depends on" />
      <Dep n="09" title="Next-day shipping priced by weight" rel="affected" t="warn" />
      <Dep n="11" title="Checkout totals snapshot" rel="affected" t="warn" />
      <Dep n="" title="#04 toner · #06 chair · #08 address" rel="independent" t="ok" />
    </Section>
</Col>
//== i3
const Dep = ({ n, title, rel, t = 'neutral' }) => <Row w="fill" gap={8} py={3}>
  <T mono s={11} c={K.faint} w={22}>{n ? '#' + n : '—'}</T>
  <T s={12} c={K.text} w="fill" truncate maxLines={1}>{title}</T>
  <Chip t={t}>{rel}</Chip>
</Row>
const Act = ({ n, children, dis = false, k = 'secondary' }) => <Row w="fill" h={32} px={10} gap={8} rounded={R.md}
  {...(k === 'primary' ? { bg: K.strong } : { stroke: dis ? K.line : K.line2 })} opacity={dis ? 0.55 : 1}>
  <I n={n} s={14} c={k === 'primary' ? K.inv : dis ? K.faint : K.text} />
  <T s={12} wt={500} c={k === 'primary' ? K.inv : dis ? K.faint : K.text} w="fill">{children}</T>
</Row>
return <Col w="fill" h="hug">
    <Section title="Verification evidence" right={<T s={11} c={K.info}>Open evidence</T>}>
      <Row w="fill" gap={10} items="start">
        {['before', 'after'].map((l, i) => <Col gap={3}>
          <Frame w={64} h={38} rounded={R.sm} bg="#f4f4f5" stroke={K.line} flex="col" p={5} gap={3}>
            <Frame w={30} h={4} rounded={2} bg="#d4d4d8" /><Frame w="fill" h={4} rounded={2} bg="#e4e4e7" />
            <Row gap={3}><Frame w={16} h={9} rounded={2} stroke={i ? '#f59e0b' : '#d4d4d8'} strokeWidth={i ? 1.5 : 1} /><Frame w={22} h={4} rounded={2} bg="#e4e4e7" /></Row>
          </Frame></Col>)}
        <Col w="fill" gap={5}>
          <Row gap={6}><I n="check" s={12} c={K.ok} /><T mono s={11} c={K.muted}>DOM qty field 10 → 100</T></Row>
          <Row gap={6}><I n="check" s={12} c={K.ok} /><T mono s={11} c={K.muted}>API qty = 100 · 200</T></Row>
        </Col>
      </Row>
    </Section>
</Col>
//== ifoot
const Dep = ({ n, title, rel, t = 'neutral' }) => <Row w="fill" gap={8} py={3}>
  <T mono s={11} c={K.faint} w={22}>{n ? '#' + n : '—'}</T>
  <T s={12} c={K.text} w="fill" truncate maxLines={1}>{title}</T>
  <Chip t={t}>{rel}</Chip>
</Row>
const Act = ({ n, children, dis = false, k = 'secondary' }) => <Row w="fill" h={32} px={10} gap={8} rounded={R.md}
  {...(k === 'primary' ? { bg: K.strong } : { stroke: dis ? K.line : K.line2 })} opacity={dis ? 0.55 : 1}>
  <I n={n} s={14} c={k === 'primary' ? K.inv : dis ? K.faint : K.text} />
  <T s={12} wt={500} c={k === 'primary' ? K.inv : dis ? K.faint : K.text} w="fill">{children}</T>
</Row>
return <Col w="fill" p={12} gap={6} strokeWeights={{ top: 1 }} stroke={K.line} bg={K.side}>
    <Act n="eye" k="primary">Preview rollback of #07 and 2 dependents</Act>
    <Row w="fill" gap={6}>
      <Row w="fill" h={30} px={10} gap={8} rounded={R.md} stroke={K.line2}><Frame w={9} h={9} rotate={45} stroke={K.info} strokeWidth={1.5} /><T s={12} wt={500}>Inspect checkpoint C2</T></Row>
      <Row w="fill" h={30} px={10} gap={8} rounded={R.md} stroke={K.line2}><I n="columns-2" s={13} c={K.text} /><T s={12} wt={500}>Compare states</T></Row>
    </Row>
    <Row w="fill" gap={6}>
      <Row w="fill" h={30} px={10} gap={8} rounded={R.md} stroke={K.line2}><I n="git-branch-plus" s={13} c={K.text} /><T s={12} wt={500}>Rewind & branch</T></Row>
      <Row w="fill" h={30} px={10} gap={8} rounded={R.md} stroke={K.line} bg={K.panel}><I n="ban" s={13} c={K.faint} /><T s={12} wt={500} c={K.faint}>Undo only #07</T></Row>
    </Row>
    <Row w="fill" gap={6} items="start" pt={2}><I n="info" s={12} c={K.faint} /><T s={11} c={K.muted} w="fill" lineHeight={15}>“Undo only #07” is unavailable: #09 and #11 were computed from this quantity and would be left inconsistent.</T></Row>
  </Col>
