const BTN = {
  Primary: { bg: K.strong, c: K.inv },
  Secondary: { stroke: K.line2, c: K.text },
  Ghost: { c: K.text },
  Danger: { bg: K.badBg, stroke: K.badLine, c: K.bad },
  Disabled: { stroke: K.line, c: K.faint, bg: K.panel }
}
const TONE_C = { Ok: [K.ok, K.okLine], Warn: [K.warn, K.warnLine], Bad: [K.bad, K.badLine], Info: [K.info, K.infoLine], Neutral: [K.muted, K.line2] }
const NODE = {
  Action: <Frame w={10} h={10} rounded={5} bg="#8f8f8f" />,
  Checkpoint: <Frame w={11} h={11} rotate={45} bg={K.bg} stroke={K.info} strokeWidth={2} />,
  Failed: <Frame w={14} h={14} rounded={7} bg={K.bad} flex="row" justify="center" items="center"><Icon name="lucide:x" size={10} color={K.inv} /></Frame>,
  Irreversible: <Frame w={12} h={12} rounded={2} bg={K.bg} stroke={K.bad} strokeWidth={2} />,
  Current: <Frame w={14} h={14} rounded={7} bg={K.strong} stroke="#7dd3fc55" strokeWidth={4} strokeAlign="outside" />,
  Pending: <Frame w={10} h={10} rounded={5} stroke={K.faint} strokeWidth={1.5} strokeDash={[2, 2]} />,
  Reverted: <Frame w={10} h={10} rounded={5} stroke={K.muted} strokeWidth={1.5} />
}
const Spec = ({ title, note, children, w = 'hug' }) => <Col w={w} gap={12} p={20} rounded={R.xl} bg={K.panel} stroke={K.line}>
  <Col gap={2}><T s={14} wt={600} c={K.strong}>{title}</T>{note ? <T s={12} c={K.muted}>{note}</T> : null}</Col>
  {children}
</Col>

return <Frame name="Components" w={1600} h="hug" flex="col" gap={24} p={40} bg={K.bg}>
  <Col gap={4}><Eyebrow>Time Machine 2.0 · Design system</Eyebrow><T s={24} wt={600} c={K.strong} letterSpacing={-0.5}>Components</T>
    <T s={13} c={K.muted}>Main components used by every screen. Instances in “02 Screens” link back here — change a variant once, every screen updates.</T></Col>
  <Row gap={24} items="start" wrap rowGap={24} w="fill">
    <Spec title="Button" note="Kind × Size · Label property. White primary matches Maritime.">
      <ComponentSet name="Button" flex="row" wrap w={420} gap={12} rowGap={12} p={16} rounded={R.lg} stroke={K.line} strokeDash={[4, 3]}>
        {['Md', 'Sm'].map(sz => Object.entries(BTN).map(([k, v]) =>
          <Component name={`Kind=${k}, Size=${sz}`} flex="row" items="center" justify="center" px={sz === 'Md' ? 14 : 10} h={sz === 'Md' ? 32 : 26} rounded={R.lg}
            {...(v.bg ? { bg: v.bg } : {})} {...(v.stroke ? { stroke: v.stroke } : {})}>
            <Text font="Geist" size={sz === 'Md' ? 13 : 12} weight={500} color={v.c} text={property('Label', 'Button')} />
          </Component>))}
      </ComponentSet>
    </Spec>
    <Spec title="Status" note="Session & execution status. Uppercase, as Maritime badges.">
      <ComponentSet name="Status" flex="col" gap={10} p={16} rounded={R.lg} stroke={K.line} strokeDash={[4, 3]}>
        {Object.entries(TONE_C).map(([k, [fg, ln]]) =>
          <Component name={`Tone=${k}`} flex="row" items="center" gap={6} px={9} h={22} rounded={11} stroke={ln}>
            <Frame w={6} h={6} rounded={3} bg={fg} />
            <Text font="Geist" size={11} weight={500} color={fg} letterSpacing={0.6} textCase="upper" text={property('Label', 'Status')} />
          </Component>)}
      </ComponentSet>
    </Spec>
    <Spec title="Timeline node" note="One shape per meaning — colour is never the only signal.">
      <ComponentSet name="Timeline node" flex="row" gap={14} p={16} rounded={R.lg} stroke={K.line} strokeDash={[4, 3]}>
        {Object.entries(NODE).map(([k, el]) => <Component name={`Kind=${k}`} w={18} h={18} flex="row" justify="center" items="center">{el}</Component>)}
      </ComponentSet>
      <Row gap={14}>{Object.keys(NODE).map(k => <T s={10} c={K.faint} w={18}>{k.slice(0, 4)}</T>)}</Row>
    </Spec>
    <Spec title="Tab" note="Underline tabs for panels; segmented control for view modes.">
      <ComponentSet name="Tab" flex="row" gap={0} p={16} rounded={R.lg} stroke={K.line} strokeDash={[4, 3]}>
        <Component name="State=Active" flex="row" items="center" px={12} h={34} strokeWeights={{ bottom: 2 }} stroke={K.strong}>
          <Text font="Geist" size={13} weight={500} color={K.strong} text={property('Label', 'Tab')} />
        </Component>
        <Component name="State=Inactive" flex="row" items="center" px={12} h={34} strokeWeights={{ bottom: 2 }} stroke="#00000000">
          <Text font="Geist" size={13} weight={500} color={K.muted} text={property('Label', 'Tab')} />
        </Component>
      </ComponentSet>
    </Spec>
  </Row>
</Frame>
