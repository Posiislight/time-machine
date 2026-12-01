const LIST = [
  ['01', 'Main agent workspace', 'History · live browser · timeline'], ['02', 'Action inspector', 'State, dependencies, inverse, evidence'],
  ['03', 'Rollback preview', 'Dry run with before/after diff'], ['04', 'Branch creation & management', 'Fork from a checkpoint, conflicts'],
  ['05', 'Branch comparison', 'Outcomes, actions, state, evidence'], ['06', 'Selective rollback', 'Dependency graph, ordered plan'],
  ['07', 'Recovery in progress', 'Inverse operations and live verification'], ['08', 'Verified recovery result', 'Expected vs actual, all checks match'],
  ['09', 'Partial recovery failure', 'One mismatch, one unverified, options'], ['10', 'Irreversible action warning', 'Compensation as a separate approval'],
  ['11', 'Session management', 'Secondary list view'], ['12', 'Demonstration entry point', 'Recorded scenarios vs live task']
]
return <Frame name="Cover" w={1440} h={900} flex="col" p={64} gap={40} bg={K.bg}>
  <Row gap={14}><Frame w={36} h={36} rounded={18} stroke="#555555" flex="row" justify="center" items="center"><I n="history" s={18} c={K.strong} /></Frame><Col><T s={18} wt={600} c={K.strong}>Time Machine 2.0</T><T s={10} c={K.muted} letterSpacing={1.2} textCase="upper">Agent recovery workspace · for Maritime</T></Col></Row>
  <Col gap={10} w={780}><T s={34} wt={600} c={K.strong} letterSpacing={-1} w="fill">Inspect, rewind and branch what an agent did — then prove it was restored.</T>
    <T s={14} c={K.muted} lineHeight={21} w="fill">High-fidelity desktop designs at 1440 × 900. All screens follow one example session: a shopping agent that misreads a quantity, on a fictional store. Tokens are OpenPencil variables; Button, Status, Timeline node and Tab are linked components.</T></Col>
  <Row w="fill" gap={12} wrap rowGap={12}>
    {LIST.map(([n, t, s]) => <Col w={300} gap={3} p={14} rounded={R.lg} bg={K.panel} stroke={K.line}><Row gap={8}><T mono s={11} c={K.info}>{n}</T><T s={13} wt={600} c={K.strong}>{t}</T></Row><T s={12} c={K.muted}>{s}</T></Col>)}
  </Row>
  <Row gap={20}><Row gap={6}><Frame w={8} h={8} rounded={2} bg={K.ok} /><T s={12} c={K.muted}>verified / recoverable</T></Row><Row gap={6}><Frame w={8} h={8} rounded={2} bg={K.warn} /><T s={12} c={K.muted}>conditional / uncertain</T></Row><Row gap={6}><Frame w={8} h={8} rounded={2} bg={K.bad} /><T s={12} c={K.muted}>failed / irreversible</T></Row></Row>
</Frame>
