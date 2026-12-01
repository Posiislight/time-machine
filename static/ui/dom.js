// Element builders. Data is only ever attached as text nodes or attributes: no markup strings are ever parsed.
const SVG_NS = 'http://www.w3.org/2000/svg';

function append(parent, child) {
  if (child === null || child === undefined || child === false || child === true) return;
  if (Array.isArray(child)) { child.forEach(c => append(parent, c)); return; }
  parent.appendChild(child instanceof Node ? child : document.createTextNode(String(child)));
}

function apply(el, attrs) {
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === 'class') el.setAttribute('class', Array.isArray(value) ? value.filter(Boolean).join(' ') : value);
    else if (key === 'style') {
      if (typeof value === 'string') el.setAttribute('style', value);
      else for (const [prop, v] of Object.entries(value)) el.style.setProperty(prop, v);
    } else if (key === 'on') {
      for (const [type, handler] of Object.entries(value)) el.addEventListener(type, handler);
    } else if (key === 'value') el.value = value;
    else if (key === 'checked' || key === 'disabled' || key === 'selected') el[key] = true;
    else if (key.startsWith('on') || /^(inner|outer)HTML$/.test(key)) throw new Error('Attribute not allowed: ' + key);
    else el.setAttribute(key, value === true ? '' : String(value));
  }
}

/** h('div', {class: 'x', on: {click: fn}}, 'text', child, [more]) */
export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  apply(el, attrs);
  children.forEach(c => append(el, c));
  return el;
}

/** Same as h for SVG elements. */
export function s(tag, attrs, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  apply(el, attrs);
  children.forEach(c => append(el, c));
  return el;
}

export function clear(el) {
  while (el.firstChild) el.removeChild(el.firstChild);
  return el;
}

export function mount(el, ...children) {
  clear(el);
  children.forEach(c => append(el, c));
  return el;
}
