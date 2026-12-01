return <Screen name="01 — Main agent workspace">
  <Frame name="slot:nav" w="fill" h={48} />
  <Row w="fill" h="fill" items="stretch">
    <Frame name="slot:side" w={300} h="fill" />
    <Col w="fill" h="fill">
      <Frame name="slot:browser" w="fill" h="fill" />
      <Frame name="slot:timeline" w="fill" h={208} />
    </Col>
  </Row>
</Screen>
//== nav
return <TopNav />
//== side
return <Sidebar sel="11" hover="07" />
//== browser
return <BrowserPane mode="live" agent="run" overlay={<AgentCursor x={848} y={250} w={236} h={48} />} />
//== timeline
return <Timeline playhead={11} />
