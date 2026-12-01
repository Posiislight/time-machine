const Sw = ({ name, hex, c, line = false }) => <Col gap={6} w={112}>
  <Frame w="fill" h={44} rounded={R.md} bg={c} {...(line ? { stroke: K.line2 } : {})} />
  <Col gap={1}><T s={12} wt={500} c={K.text}>{name}</T><T mono s={11} c={K.faint}>{hex}</T></Col>
</Col>
const Group = ({ title, note, children }) => <Col w="fill" gap={12}><Row gap={10}><T s={14} wt={600} c={K.strong}>{title}</T><T s={12} c={K.muted}>{note}</T></Row><Row w="fill" gap={14} wrap rowGap={16}>{children}</Row></Col>
return <Frame name="Tokens" w={1600} h="hug" flex="col" gap={32} p={40} bg={K.bg}>
  <Col gap={4}><Eyebrow>Time Machine 2.0 · Design system</Eyebrow><T s={24} wt={600} c={K.strong} letterSpacing={-0.5}>Tokens</T><T s={13} c={K.muted}>Bound to OpenPencil variables “Color” and “Scale”. Dark is the only theme — it matches Maritime’s dashboard.</T></Col>
  <Group title="Surfaces" note="Near-black ground, one step per elevation">
    <Sw name="bg/canvas" hex="#0A0A0A" c={K.bg} line /><Sw name="bg/sidebar" hex="#0C0C0C" c={K.side} line /><Sw name="bg/panel" hex="#111111" c={K.panel} line /><Sw name="bg/raised" hex="#171717" c={K.raised} line /><Sw name="bg/hover" hex="#1C1C1C" c={K.hover} line /><Sw name="bg/inset" hex="#060606" c={K.inset} line />
    <Sw name="border/default" hex="#262626" c={K.line} /><Sw name="border/strong" hex="#333333" c={K.line2} />
  </Group>
  <Group title="Text" note="">
    <Sw name="text/strong" hex="#FFFFFF" c={K.strong} /><Sw name="text/body" hex="#D4D4D4" c={K.text} /><Sw name="text/muted" hex="#8F8F8F" c={K.muted} /><Sw name="text/faint" hex="#5C5C5C" c={K.faint} />
  </Group>
  <Group title="Semantic" note="Restrained. Green = verified/recoverable · Amber = conditional/uncertain · Red = failure/irreversible · Blue = checkpoint/info">
    <Sw name="ok/fg" hex="#4ADE80" c={K.ok} /><Sw name="ok/line" hex="#14532D" c={K.okLine} /><Sw name="warn/fg" hex="#FBBF24" c={K.warn} /><Sw name="warn/line" hex="#4A3B10" c={K.warnLine} />
    <Sw name="bad/fg" hex="#F87171" c={K.bad} /><Sw name="bad/line" hex="#7F1D1D" c={K.badLine} /><Sw name="info/fg" hex="#7DD3FC" c={K.info} /><Sw name="info/line" hex="#1E3A4A" c={K.infoLine} />
  </Group>
  <Group title="Branch lines" note="Active branch is the only saturated line">
    <Sw name="branch/active" hex="#7DD3FC" c={K.bA} /><Sw name="branch/main" hex="#D4D4D4" c={K.bM} /><Sw name="branch/historical" hex="#4A4A4A" c={K.bH} />
  </Group>
  <Row w="fill" gap={48} items="start">
    <Col gap={10} w={520}><T s={14} wt={600} c={K.strong}>Typography · Geist / Geist Mono</T>
      {[[22, 600, 'Page title', '22/28 · 600 · −0.5'], [18, 600, 'Section heading', '18/24 · 600'], [14, 600, 'Panel heading', '14/20 · 600'], [13, 400, 'Body and list rows', '13/18 · 400–500'], [12, 400, 'Secondary and table text', '12/17'], [11, 500, 'EYEBROW LABEL', '11 · 500 · +0.8 caps']].map(([s, w, l, spec]) =>
        <Row w="fill" justify="between" items="end" pb={6} strokeWeights={{ bottom: 1 }} stroke={K.line}><T s={s} wt={w} c={K.strong}>{l}</T><T mono s={11} c={K.faint}>{spec}</T></Row>)}
      <Row w="fill" justify="between" items="end"><T mono s={12} c={K.text}>checkpoint C2 · act_8f21c · 09:41:51</T><T mono s={11} c={K.faint}>Geist Mono 12 · ids, times, code</T></Row>
    </Col>
    <Col gap={10} w={400}><T s={14} wt={600} c={K.strong}>Spacing and radius</T>
      <Row gap={10} items="end">{[4, 8, 12, 16, 20, 24, 32].map(n => <Col gap={4} items="center"><Frame w={n} h={n} rounded={2} bg={K.bA} /><T mono s={10} c={K.faint}>{n}</T></Col>)}</Row>
      <Row gap={14} pt={8}>{[['sm', 4], ['md', 6], ['lg', 8], ['xl', 12]].map(([l, r]) => <Col gap={4} items="center"><Frame w={52} h={36} rounded={r} stroke={K.line2} /><T mono s={10} c={K.faint}>{l} · {r}</T></Col>)}</Row>
      <T s={12} c={K.muted} w="fill" lineHeight={17}>4-pt base. Controls 32 px (26 compact). Rows 28–52 px. Panels 8 px, dialogs 12 px.</T>
    </Col>
    <Col gap={10} w={520}><T s={14} wt={600} c={K.strong}>Status and reversibility</T>
      <Row gap={8} wrap rowGap={8} w="fill"><Pill t="Ok">Running</Pill><Pill t="Warn">Paused</Pill><Pill t="Info">Recovering</Pill><Pill t="Bad">Failed</Pill><Pill t="Neutral">Idle</Pill></Row>
      <Row gap={8} wrap rowGap={8} w="fill"><Rev r="rev" /><Rev r="cond" /><Rev r="irr" /><Rev r="ro" /><Rev r="comp" /><Ckpt id="C2" /></Row>
      <T s={12} c={K.muted} w="fill" lineHeight={17}>Every status pairs an icon or shape with colour so it never relies on colour alone.</T>
    </Col>
  </Row>
</Frame>
