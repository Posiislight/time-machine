const Spec2 = ({ title, note, w = 'fill', children }) => <Col w={w} gap={12} p={20} rounded={R.xl} bg={K.panel} stroke={K.line}>
  <Col gap={2}><T s={14} wt={600} c={K.strong}>{title}</T>{note ? <T s={12} c={K.muted}>{note}</T> : null}</Col>{children}</Col>
const MenuItem = ({ n, l, k, danger = false, dis = false }) => <Row w="fill" h={28} px={8} gap={8} rounded={R.sm} opacity={dis ? 0.45 : 1}><I n={n} s={14} c={danger ? K.bad : K.muted} /><T s={12} c={danger ? K.bad : K.text} w="fill">{l}</T>{k ? <T mono s={10} c={K.faint}>{k}</T> : null}</Row>
return <Frame name="Patterns" w={1600} h="hug" flex="col" gap={24} p={40} bg={K.bg}>
  <Col gap={4}><Eyebrow>Time Machine 2.0 · Design system</Eyebrow><T s={24} wt={600} c={K.strong} letterSpacing={-0.5}>Patterns</T><T s={13} c={K.muted}>Reusable interaction patterns used across screens 01–12.</T></Col>
  <Row w="fill" gap={20} items="start">
    <Spec2 title="Input and tabs" note="Focus = 1 px white border. Never a glow.">
      <Row w="fill" h={34} px={10} gap={6} rounded={R.md} bg={K.bg} stroke={K.line2}><I n="search" s={13} c={K.faint} /><T s={12} c={K.faint}>Default</T></Row>
      <Row w="fill" h={34} px={10} gap={6} rounded={R.md} bg={K.bg} stroke={K.focus}><I n="git-branch" s={13} c={K.muted} /><T mono s={13} c={K.strong}>fix-paper-qty</T></Row>
      <Row w="fill" h={34} px={10} gap={6} rounded={R.md} bg={K.badBg} stroke={K.badLine}><T s={12} c={K.bad} w="fill">Branch name already exists</T><I n="circle-x" s={13} c={K.bad} /></Row>
      <Row w="fill" gap={0} strokeWeights={{ bottom: 1 }} stroke={K.line}><Tab on>Overview</Tab><Tab>Evidence</Tab></Row>
    </Spec2>
    <Spec2 title="Tooltip and context menu">
      <Row gap={6} px={8} py={5} rounded={R.md} bg="#ffffff"><T s={11} wt={500} c={K.inv}>Preview rollback to C2</T><Kbd>R</Kbd></Row>
      <Col w={220} p={4} rounded={R.lg} bg={K.raised} stroke={K.line2} shadow="0 12 32 #000000b3">
        <MenuItem n="eye" l="Preview rollback" k="R" /><MenuItem n="git-branch-plus" l="Rewind & branch" k="B" /><MenuItem n="columns-2" l="Compare states" /><MenuItem n="ban" l="Undo only this" dis />
        <Frame w="fill" h={1} bg={K.line} /><MenuItem n="flag" l="Mark as bad action" danger />
      </Col>
    </Spec2>
    <Spec2 title="Diff viewer" note="Left rule carries meaning; strike-through = old value.">
      <Col w="fill" rounded={R.lg} stroke={K.line} overflow="hidden">
        <DiffRow fw={90} py={7} field="Paper qty" before="100" after="10" t="ok" />
        <DiffRow fw={90} py={7} field="Deliver to" before="Warehouse B" after="HQ" t="warn" />
        <DiffRow fw={90} py={7} field="Email" before="sent" after="sent" t="bad" note="irreversible" />
        <DiffRow fw={90} py={7} field="Coupon" before="OFFICE15" after="OFFICE15" />
      </Col>
    </Spec2>
    <Spec2 title="Timeline and branch connectors" note="Shapes differ as well as colour.">
      <Frame w="fill" h={118} rounded={R.md} bg={K.side} stroke={K.line} overflow="hidden">
        <Vector position="absolute" x={0} y={0} w={420} h={118} d="M 20 70 L 400 70" stroke={K.bA} strokeWidth={2} />
        <Vector position="absolute" x={0} y={0} w={420} h={118} d="M 120 70 C 140 70 140 28 165 28 L 330 28" stroke={K.bH} strokeWidth={2} />
        <Vector position="absolute" x={0} y={0} w={420} h={118} d="M 220 70 C 240 70 240 106 265 106 L 380 106" stroke={K.muted} strokeWidth={1.5} strokeDash={[4, 3]} />
        {[[40, 70, 'Action'], [80, 70, 'Action'], [120, 70, 'Checkpoint'], [170, 70, 'Failed'], [220, 70, 'Checkpoint'], [280, 70, 'Current'], [340, 70, 'Irreversible'], [380, 70, 'Pending']].map(([x, y, k]) => <Frame position="absolute" x={x - 9} y={y - 9} w={18} h={18} flex="row" justify="center" items="center"><Node k={k} /></Frame>)}
      </Frame>
    </Spec2>
  </Row>
  <Row w="fill" gap={20} items="start">
    <Spec2 title="Drawer and dialog" note="Drawer = inspect. Dialog = commit. Always a scrim, Esc to close.">
      <Row w="fill" gap={10}>
        <Col w="fill" h={120} rounded={R.lg} bg={K.side} stroke={K.line2} p={10} gap={6}><Row gap={6}><Frame w={40} h={5} rounded={2} bg={K.line2} /></Row><Frame w="fill" h={5} rounded={2} bg={K.line} /><Frame w="fill" h={5} rounded={2} bg={K.line} /><T s={10} c={K.faint}>Drawer · 380 px</T></Col>
        <Col w="fill" h={120} rounded={R.xl} bg={K.panel} stroke={K.line2} p={10} gap={6} shadow="0 12 32 #000000b3"><Frame w={60} h={5} rounded={2} bg={K.line2} /><Frame w="fill" h={5} rounded={2} bg={K.line} /><Frame w="fill" h="fill" /><Row w="fill" justify="end" gap={4}><Frame w={28} h={14} rounded={3} stroke={K.line2} /><Frame w={40} h={14} rounded={3} bg={K.strong} /></Row></Col>
      </Row>
    </Spec2>
    <Spec2 title="Empty state">
      <Col w="fill" gap={8} items="center" p={18} rounded={R.lg} stroke={K.line} strokeDash={[4, 3]}>
        <I n="git-branch" s={20} c={K.faint} /><T s={13} wt={500} c={K.text}>No branches yet</T><T s={12} c={K.muted} textAlign="center" w="fill">Branch from any checkpoint to try different instructions.</T><Btn k="Secondary" sz="Sm">Create branch</Btn>
      </Col>
    </Spec2>
    <Spec2 title="Loading state" note="Skeleton rows; spinner only for running actions.">
      <Col w="fill" gap={10}>{[0.9, 0.6, 0.75].map(w => <Row w="fill" gap={10}><Frame w={16} h={16} rounded={8} bg={K.raised} /><Col w="fill" gap={5}><Frame w="fill" h={9} rounded={3} bg={K.raised} /><Frame w={Math.round(220 * w)} h={7} rounded={3} bg={K.hover} /></Col></Row>)}</Col>
    </Spec2>
    <Spec2 title="Error state">
      <Banner t="bad" n="circle-x" title="Couldn’t read the live page">Time Machine lost the connection to the Maritime VM. Nothing was changed.</Banner>
      <Row gap={8}><Btn k="Secondary" sz="Sm">Retry</Btn><Btn k="Ghost" sz="Sm">View logs</Btn></Row>
    </Spec2>
  </Row>
</Frame>
