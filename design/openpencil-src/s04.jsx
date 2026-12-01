return <Screen name="04 — Branch creation & management">
  <Frame name="slot:nav" w="fill" h={48} />
  <Row w="fill" h="fill" items="stretch">
    <Frame name="slot:branches" w={300} h="fill" />
    <Col w="fill" h="fill">
      <Frame name="slot:graph" w="fill" h={420} />
      <Frame name="slot:history" w="fill" h="fill" />
    </Col>
    <Frame name="slot:create" w={400} h="fill" />
  </Row>
</Screen>
//== nav
return <TopNav status="paused" />
//== branches
const BranchCard = ({ name, state, t, line, sub, stats, active = false, actions }) =>
  <Row w="fill" gap={0} items="stretch" rounded={R.lg} stroke={active ? K.line2 : K.line} bg={active ? K.hover : K.panel} overflow="hidden">
    <Frame w={3} h="fill" bg={line} />
    <Col w="fill" p={12} gap={8}>
      <Row w="fill" justify="between"><Row gap={6}><I n="git-branch" s={13} c={line} /><T mono s={13} wt={600} c={K.strong}>{name}</T></Row><Pill t={t}>{state}</Pill></Row>
      <T s={12} c={K.muted} w="fill">{sub}</T>
      <Row gap={10}>{stats.map(([ic, v, c]) => <Row gap={4}><I n={ic} s={12} c={c || K.faint} /><T s={11} c={K.muted}>{v}</T></Row>)}</Row>
      <Row gap={6}>{actions}</Row>
    </Col>
  </Row>
return <Col name="Branches" w={300} h="fill" bg={K.side} strokeWeights={{ right: 1 }} stroke={K.line}>
  <Row w="fill" justify="between" px={14} h={44} strokeWeights={{ bottom: 1 }} stroke={K.line}>
    <Row gap={8}><T s={13} wt={600} c={K.strong}>Branches</T><T mono s={11} c={K.faint}>3</T></Row>
    <IconBtn n="git-branch-plus" box={26} s={14} c={K.text} />
  </Row>
  <Col w="fill" p={12} gap={10}>
    <BranchCard name="main" state="Active" t="Info" line={K.bA} active sub="Northwind Supply is at main @ #11. Paused at checkout."
      stats={[['list', '11 actions'], ['diamond', '3 checkpoints', K.info], ['circle-x', '1 failed', K.bad]]}
      actions={<><Btn k="Secondary" sz="Sm">Inspect</Btn><Btn k="Secondary" sz="Sm">Compare…</Btn></>} />
    <BranchCard name="fix-paper-qty" state="Draft" t="Neutral" line={K.muted} sub="From C2 · instructions edited · not started. Nothing has run on this branch."
      stats={[['list', '5 inherited'], ['pencil', 'edited prompt']]}
      actions={<><Btn k="Secondary" sz="Sm">Edit</Btn><Btn k="Ghost" sz="Sm">Discard</Btn></>} />
    <BranchCard name="attempt-1" state="Historical" t="Neutral" line={K.bH} sub="From C1 · abandoned 09:38 after coupon was rejected. Read-only record."
      stats={[['list', '3 actions'], ['circle-x', '1 failed', K.bad]]}
      actions={<><Btn k="Secondary" sz="Sm">View history</Btn><Btn k="Secondary" sz="Sm">Switch…</Btn></>} />
  </Col>
  <Frame w="fill" h="fill" />
  <Col w="fill" p={14} gap={6} strokeWeights={{ top: 1 }} stroke={K.line}>
    <Row gap={6}><I n="info" s={13} c={K.muted} /><T s={12} wt={500} c={K.text}>Switching is a view change</T></Row>
    <T s={12} c={K.muted} w="fill" lineHeight={17}>Selecting another branch shows its history. It never changes the website — restoring external state always asks first.</T>
  </Col>
</Col>
//== graph
const X = (i) => 70 + i * 62
const yA = 90, yM = 190, yB = 300
const main = ACTIONS.slice(0, 11)
return <Col name="Branch graph" w="fill" h={420} bg={K.bg} strokeWeights={{ bottom: 1 }} stroke={K.line}>
  <Row w="fill" h={44} px={16} justify="between" strokeWeights={{ bottom: 1 }} stroke={K.line}>
    <Row gap={0}><Tab on>Graph</Tab><Tab>List</Tab></Row>
    <Row gap={8}><T s={12} c={K.muted}>Select a checkpoint to branch from</T><Row gap={2}><IconBtn n="zoom-out" box={24} s={13} /><IconBtn n="zoom-in" box={24} s={13} /></Row></Row>
  </Row>
  <Frame name="Graph canvas" w="fill" h="fill" overflow="hidden">
    {Array.from({ length: 13 }, (_, i) => <Frame position="absolute" x={X(i)} y={30} w={1} h={330} bg="#121212" />)}
    {/* attempt-1 historical */}
    <Vector position="absolute" x={0} y={0} w={760} h={376} d={`M ${X(2)} ${yM} C ${X(2) + 34} ${yM} ${X(2) + 20} ${yA} ${X(2) + 56} ${yA} L ${X(5)} ${yA}`} stroke={K.bH} strokeWidth={2} />
    {[[3, 'Apply SPRING10'], [4, 'Retry coupon'], [5, 'Coupon rejected']].map(([i, l], k) => <Frame position="absolute" x={X(i) - 6} y={yA - 6} w={12} h={12} rounded={6} bg={k === 2 ? K.bad : K.bH} />)}
    <T position="absolute" x={X(5) + 14} y={yA - 8} s={12} c={K.faint}>attempt-1 · abandoned</T>
    {/* main */}
    <Vector position="absolute" x={0} y={0} w={760} h={376} d={`M 40 ${yM} L ${X(10)} ${yM}`} stroke={K.bA} strokeWidth={2.5} />
    {main.map((a, i) => <Frame position="absolute" x={X(i) - 9} y={yM - 9} w={18} h={18} flex="row" justify="center" items="center"><Node k={a.s === 'fail' ? 'Failed' : i === 10 ? 'Current' : a.ck ? 'Checkpoint' : 'Action'} /></Frame>)}
    {main.map((a, i) => <T position="absolute" x={X(i) - 8} y={yM + 14} mono s={10} c={K.faint}>{a.n}</T>)}
    {main.filter(a => a.ck).map(a => <T position="absolute" x={X(+a.n - 1) - 8} y={yM - 30} mono s={11} wt={600} c={K.info}>{a.ck}</T>)}
    <T position="absolute" x={X(10) + 16} y={yM - 9} mono s={12} wt={600} c={K.strong}>main</T>
    <Row position="absolute" x={X(10) - 44} y={yM - 40}><Chip t="ok" n="radio">live site</Chip></Row>
    {/* selected branch point */}
    <Frame position="absolute" x={X(4) - 16} y={yM - 16} w={32} h={32} rounded={16} stroke={K.info} strokeWidth={1.5} strokeDash={[3, 3]} />
    {/* new branch (draft) */}
    <Vector position="absolute" x={0} y={0} w={760} h={376} d={`M ${X(4)} ${yM} C ${X(4) + 34} ${yM} ${X(4) + 20} ${yB} ${X(4) + 56} ${yB} L ${X(7)} ${yB}`} stroke={K.muted} strokeWidth={2} strokeDash={[5, 4]} />
    {[[5, '06'], [6, '+']].map(([i, l]) => <Frame position="absolute" x={X(i) - 6} y={yB - 6} w={12} h={12} rounded={6} stroke={K.muted} strokeWidth={1.5} strokeDash={[2, 2]} />)}
    <T position="absolute" x={X(5) - 14} y={yB + 12} s={10} c={K.faint}>replay #06</T>
    <T position="absolute" x={X(6) - 10} y={yB + 12} s={10} c={K.faint}>new prompt</T>
    <Row position="absolute" x={X(7) + 12} y={yB - 10} gap={6}><T mono s={12} wt={600} c={K.text}>fix-paper-qty</T><Chip>draft</Chip></Row>
    {/* callout */}
    <Col position="absolute" x={X(4) - 214} y={yM + 34} w={190} gap={3} p={10} rounded={R.md} bg={K.raised} stroke={K.line2} shadow="0 8 24 #00000099">
      <Row gap={6}><Frame w={9} h={9} rotate={45} stroke={K.info} strokeWidth={1.5} /><T s={12} wt={600} c={K.strong}>Branch point · C2</T></Row>
      <T s={11} c={K.muted} w="fill">After #05 · 09:41:51 · cart $640.80, coupon applied</T>
    </Col>
  </Frame>
</Col>
//== history
const rows = ACTIONS.slice(5, 11)
return <Col name="Original execution history" w="fill" h="fill" bg={K.bg}>
  <Row w="fill" h={40} px={16} justify="between" strokeWeights={{ bottom: 1 }} stroke={K.line}>
    <Row gap={8}><T s={13} wt={600} c={K.strong}>Original history after C2</T><T s={12} c={K.muted}>main · stays intact on its branch</T></Row>
    <T s={12} c={K.info}>Open full history</T>
  </Row>
  <Col w="fill" px={8} py={4}>
    {rows.map(a => <Row w="fill" gap={10} px={8} py={7} strokeWeights={{ bottom: 1 }} stroke="#151515">
      <I n={STAT[a.s][0]} s={14} c={STAT[a.s][1]} />
      <T mono s={11} c={K.faint} w={24}>#{a.n}</T>
      <T s={12} c={K.text} w="fill">{a.title}</T>
      <T mono s={11} c={K.muted} w={110}>{a.type}</T>
      <Frame w={100} flex="row"><Rev r={a.r} /></Frame>
      <T mono s={11} c={K.faint} w={60} textAlign="right">{a.time}</T>
    </Row>)}
  </Col>
</Col>
//== create
const Radio = ({ on, title, children }) => <Row w="fill" gap={10} p={10} rounded={R.md} items="start" stroke={on ? K.line2 : K.line} {...(on ? { bg: K.hover } : {})}>
  <Frame w={14} h={14} rounded={7} stroke={on ? K.strong : K.line2} strokeWidth={on ? 4 : 1} />
  <Col w="fill" gap={2}><T s={12} wt={500} c={K.strong}>{title}</T><T s={11} c={K.muted} w="fill" lineHeight={15}>{children}</T></Col>
</Row>
const Label = ({ children, right = null }) => <Row w="fill" justify="between"><T s={12} wt={500} c={K.text}>{children}</T>{right}</Row>
return <Col name="New branch panel" w={400} h="fill" bg={K.side} strokeWeights={{ left: 1 }} stroke={K.line}>
  <Row w="fill" h={44} px={16} justify="between" strokeWeights={{ bottom: 1 }} stroke={K.line}>
    <Row gap={8}><I n="git-branch-plus" s={14} c={K.strong} /><T s={13} wt={600} c={K.strong}>New branch from C2</T></Row>
    <IconBtn n="x" box={24} s={14} />
  </Row>
  <Col w="fill" h="fill" p={16} gap={14}>
    <Col w="fill" gap={6}>
      <Label>Branch name</Label>
      <Row w="fill" h={34} px={10} gap={6} rounded={R.md} bg={K.bg} stroke={K.focus}><I n="git-branch" s={13} c={K.muted} /><T mono s={13} c={K.strong}>fix-paper-qty</T><Frame w={1} h={16} bg={K.strong} /></Row>
    </Col>
    <Col w="fill" gap={6}>
      <Label right={<T s={11} c={K.info}>View original</T>}>Agent instructions</Label>
      <Col w="fill" p={10} gap={6} rounded={R.md} bg={K.bg} stroke={K.line2}>
        <T s={12} c={K.text} w="fill" lineHeight={18}>Restock Q4 office supplies for HQ: 10 boxes of A4 paper and 2 HP 26A toner. Apply any valid coupon.</T>
        <Row w="fill" gap={0} items="stretch"><Frame w={2} h="fill" bg={K.ok} /><T s={12} c={K.ok} w="fill" pl={8} lineHeight={18}>Never exceed 20 units of any item without asking me. Keep delivery to HQ, standard shipping.</T></Row>
      </Col>
      <T s={11} c={K.faint}>+1 sentence vs main · the agent resumes from C2 with this prompt</T>
    </Col>
    <Col w="fill" gap={8}>
      <Label>External state</Label>
      <Banner t="warn" n="globe" title="Northwind Supply is not on C2 right now.">The live cart is at main @ #11. Creating a branch doesn’t move it.</Banner>
      <Radio on title="Restore Northwind to C2, then continue">Runs the 4 inverse operations from the rollback preview first. You’ll review them before anything executes.</Radio>
      <Radio title="Create branch only">Saves history and instructions. The website and agent are left untouched.</Radio>
    </Col>
    <Row w="fill" gap={10} p={12} rounded={R.lg} bg={K.badBg} stroke={K.badLine} items="start">
      <I n="git-merge" s={15} c={K.bad} />
      <Col w="fill" gap={6}>
        <T s={12} wt={600} c={K.strong}>Conflict: cart changed outside the agent</T>
        <T s={11} c={K.text} w="fill" lineHeight={16}>At 09:44:10 sam@acme.co added “Desk organiser × 1”. Restoring to C2 would remove it.</T>
        <Row gap={6}><Row h={24} px={8} gap={5} rounded={R.sm} bg={K.hover} stroke={K.line2}><I n="check" s={12} c={K.strong} /><T s={11} wt={500} c={K.strong}>Keep their item</T></Row><Row h={24} px={8} rounded={R.sm} stroke={K.line}><T s={11} wt={500} c={K.muted}>Remove it</T></Row></Row>
      </Col>
    </Row>
  </Col>
  <Row w="fill" p={16} gap={8} justify="end" strokeWeights={{ top: 1 }} stroke={K.line}>
    <Btn k="Ghost">Cancel</Btn>
    <Btn k="Secondary">Create only</Btn>
    <IBtn n="eye" k="primary">Review restore</IBtn>
  </Row>
</Col>
