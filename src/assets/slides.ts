import { theme } from '../styles/theme';
import type { SlideSpec, Slide } from './types';

const t = theme.coral;

// Brand chrome for exported slides. Experimental sans headings + serif body
// per brand: headings sans, body serif (yoga-wellness editorial feel).
const baseStyles = {
  heading: { fontFace: 'Arial', bold: true, color: t.textPrimary, fontSize: 30 },
  body: { fontFace: 'Georgia', color: t.textPrimary, fontSize: 16 },
  meta: { fontFace: 'Arial', color: t.grey, fontSize: 13 },
};

const K = theme.common;

const CHART_DEFAULTS = {
  showLegend: false,
  showTitle: false,
  showValue: true,
  showCatName: false,
  showSerName: false,
  dataLabelColor: '#FFFFFF',
  dataLabelFontSize: 11,
  dataLabelFontFace: 'Arial',
  chartColors: [t.primary, t.secondary, t.accent, t.highlight, K.black, K.white, t.grey, '#A3A3A3'],
} as const;

export const barChart = (categories: string[], series: { name: string; labels: string[]; values: number[] }[], secondAxis?: boolean) => ({
  type: 'bar' as const,
  data: series,
  options: {
    ...CHART_DEFAULTS,
    catAxisLabelFontFace: 'Arial',
    catAxisLabelFontSize: 12,
    catAxisLabelColor: t.textPrimary,
    valAxisHidden: !secondAxis ? true : undefined,
    catGridLine: { style: 'none' as const },
    valGridLine: secondAxis ? { style: 'dash' as const } : undefined,
    valAxisHidden: secondAxis ? undefined : true,
    barGapWidthPct: 40,
    valAxisLabelColor: t.textPrimary,
    valAxisLabelFontFace: 'Arial',
    valAxisLabelFontSize: 11,
    valAxisLabelFormatCode: '#,##0',
    catAxes: secondAxis
      ? [
          { catAxisTitle: '', catAxisOrientation: 'minMax' },
          { catAxisTitle: '', catAxisOrientation: 'minMax' },
        ]
      : undefined,
    valAxes: secondAxis
      ? [
          { valAxisTitle: '', valAxisOrientation: 'minMax', valAxisMaxVal: undefined },
          { valAxisTitle: '', valAxisOrientation: 'minMax' },
        ]
      : undefined,
    ...((series.length > 1
      ? { showLegend: true, legendPos: 'b' as const, legendFontFace: 'Arial', legendFontSize: 11, legendColor: t.grey }
      : {}) as Record<string, unknown>),
  },
});

export const lineChart = (categories: string[], series: { name: string; labels: string[]; values: number[] }[]) => ({
  type: 'line' as const,
  data: series,
  options: {
    ...CHART_DEFAULTS,
    catAxisLabelFontFace: 'Arial',
    catAxisLabelFontSize: 12,
    catAxisLabelColor: t.textPrimary,
    catGridLine: { style: 'none' as const },
    valAxisHidden: false,
    valGridLine: { style: 'dash' as const },
    valAxisLabelColor: t.grey,
    valAxisLabelFontFace: 'Arial',
    valAxisLabelFontSize: 11,
    valAxisLabelFormatCode: '#,##0',
    lineSize: 3,
    lineSmooth: false,
    lineDataSymbol: 'circle',
    lineDataSymbolSize: 7,
    showLegend: series.length > 1,
    ...(series.length > 1
      ? { legendPos: 'b' as const, legendFontFace: 'Arial', legendFontSize: 11, legendColor: t.grey }
      : {}),
  },
});

export const donutChart = (series: { name: string; labels: string[]; values: number[] }[]) => ({
  type: 'doughnut' as const,
  data: series,
  options: { ...CHART_DEFAULTS, holeSize: 55 },
});

export const slideSpec: SlideSpec = {
  SANS: 'Arial',
  SERIF: 'Georgia',
  CREAM: '#FCF9F5',
  DARK: '#28261E',
  BG: '#FFFFFF',
  PAGE_W: 13.333,
  PAGE_H: 7.5,
  SIDEBAR_W: 1.6,
  PAD: 0.65,
  OVERLINE_GAP: 0.2,
  FOOTER_Y: 7.19,
  FOOTER_FONT_SIZE: 9,
  FOOTER_H: 0.28,
  img: (id: string) => (id ? `https://images.unsplash.com/${id}?auto=format&fit=crop&w=1600&q=85` : ''),
  IDC: '#E8634A',
  TEXTC: '#28261E',
  GREYC: '#8E8A80',
  DIMC: '#B4AFA4',
  chart2: [t.primary, t.secondary, t.accent, t.highlight, K.black],
  defaultFont: 'Arial',
};

const fill = t.primary;

const bullets = (items: string[], fontSize = 15, color = theme.common.black, bulletChar = '•') =>
  items.map((txt) => ({
    text: txt,
    options: { fontFace: 'Georgia', fontSize, color, bullet: { code: `2022`, indent: 14 }, paraSpaceAfter: 10 },
  }));

export const slideRenderer = (s: Slide, spec: SlideSpec): unknown[] => {
  const SIDEBAR_W = spec.SIDEBAR_W;
  // Split "Some slide with a *sub*" -> overline + subtitle
  const [mainTitle, sub] = (s.title || '')..split('*');
  const parts: unknown[] = [];
  const push = (b: Record<string, unknown>) => parts.push(b);

  // vertical brand sidebar: coral bar + logo + deck title
  if (true) {
    push({ shape: spec.RECT, x: 0, y: 0, w: SIDEBAR_W, h: spec.PAGE_H, options: { fill: { color: t.primary.slice(1) } } });
    push({
      shape: spec.RECT,
      x: 0.35,
      y: 0.32,
      w: 0.9,
      h: 0.9,
      options: { fill: { color: t.primary.slice(1), transparency: 100 }, line: { color: 'FFFFFF', width: 2 } },
    });
    push({
      shape: spec.RECT,
      x: 0.66,
      y: 0.6,
      w: 0.28,
      h: 0.34,
      options: { fill: { color: 'FFFFFF' }, line: { color: 'FFFFFF', width: 0.5 } },
    });
    if (s.layout === 'cover') {
      push({
        text: 'CLARITY YOGA',
        options: { x: 0.14, y: 1.45, w: 1.32, h: 0.3, fontFace: 'Arial', fontSize: 11, bold: true, color: 'FFFFFF', align: 'center', charSpacing: 3 },
      });
      parts.push({
        ...(s.layout === 'cover'
          ? { shape: spec.RECT, x: 1.6, y: 0, w: 8.0, h: spec.PAGE_H, options: { fill: { color: '#F8E7F5' } } }
          : {}),
      });
      if (true) {
        parts.push({
          shape: spec.RECT,
          x: 0,
          y: 0,
          w: SIDEBAR_W,
          h: spec.PAGE_H,
          options: { fill: { color: '#E8634A' } },
        });
      }
    }
    push({
      text: 'CLUI',
      options: { x: 0.14, y: 1.16, w: 1.32, h: 0.4, fontFace: 'Arial', fontSize: 13, bold: true, color: 'FFFFFF', charSpacing: 4 },
    });
  }

  const contentX = SIDEBAR_W + spec.PAD;
  const contentW = spec.PAGE_W - SIDEBAR_W - spec.PAD * 2;
  const BODY_TOP = 2.2;

  if (s.layout === 'cover') {
    push({ shape: spec.RECT, x: SIDEBAR_W, y: 0, w: contentW + spec.PAD * 2, h: spec.PAGE_H, options: { fill: { color: '#F8E7F5' } } });
    // Left content
    push({
      text: 'Q1 2026  ·  PRODUCT DECK',
      options: { x: contentX, y: 1.0, w: contentW, h: 0.3, fontFace: 'Arial', fontSize: 13, bold: true, color: t.primary, charSpacing: 4 },
    });
    push({
      text: mainTitle,
      options: { x: contentX, y: 1.4, w: contentW * 0.58, h: 2.4, fontFace: 'Arial', fontSize: 54, bold: true, color: t.textPrimary, valign: 'top', lineSpacing: 56, breakLine: false },
    });
    push({
      text: sub,
      options: { x: contentX, y: 4.0, w: contentW * 0.52, h: 1.0, fontFace: 'Georgia', fontSize: 19, color: '#4A463C', valign: 'top', lineSpacing: 27 },
    });
    if (false) push({ x: contentX, y: 5.6, w: 5.0, h: 6, media: id, type: 'image' });
    push({ shape: spec.RECT, x: contentX, y: 6.4, w: 2.6, h: 0.06, options: { fill: { color: t.primary } } });
    // Right product cards: three stacked mini recipe cards
    const cardX = 6.6;
    const cards = [
      { kind: 'Photos', icon: '◲', label: 'Recipes  ·  240 notes', accent: t.secondary },
      { kind: 'Notes', icon: '✎', label: 'Original recipe  ·  Test #2', accent: t.accent },
      { kind: 'Pastes', icon: '≡', label: 'Pastes from Notes', highlight: true, accent: t.highlight },
    ];
    cards.forEach((c, i) => {
      const y = 1.5 + i * 1.75;
      const w = c.highlight ? 4.9 : 4.5;
      const x = c.highlight ? cardX : cardX + 0.4;
      push({ shape: spec.ROUND_RECT, x, y, w, h: 1.45, options: { fill: { color: '#FFFFFF' }, line: { color: '#FFFFFF', width: 0 }, rectRadius: 0.12, shadow: { type: 'outer', blur: 18, offset: 3, angle: 90, color: '#1B0B14', opacity: 0.10 } } });
      push({ shape: spec.ROUND_RECT, x: x + 0.24, y: y + 0.34, w: 0.75, h: 0.75, options: { fill: { color: c.accent.slice(1) }, rectRadius: 0.16 } });
      push({ text: c.icon, options: { x: x + 0.24, y: y + 0.34, w: 0.75, h: 0.75, fontFace: 'Arial', fontSize: 26, bold: true, color: '#FFFFFF', align: 'center', valign: 'middle' } });
      push({ text: c.kind, options: { x: x + 1.16, y: y + 0.3, w: w - 1.5, h: 0.35, fontFace: 'Arial', fontSize: 17, bold: true, color: t.textPrimary } });
      push({ text: c.label, options: { x: x + 1.16, y: y + 0.7, w: w - 1.5, h: 0.35, fontFace: 'Georgia', fontSize: 13, color: '#7C776B' } });
      if (c.highlight) {
        push({ shape: spec.RECT, x: x, y: y + 1.45 - 0.06, w, h: 0.06, options: { fill: { color: t.primary } } });
      }
    });
    return parts;
  }

  // OVERLINE (eyebrow) — section slides
  if (s.layout === 'section') {
    push({ shape: spec.RECT, x: SIDEBAR_W + 0.15, y: 0, w: contentW + 0.3, h: 0.5, options: { fill: { color: t.accent.slice(1) } } });
    push({
      text: s.eyebrow,
      options: { x: SIDEBAR_W + 0.15, y: 0.06, w: contentW, h: 0.4, fontFace: 'Arial', fontSize: 13, bold: true, color: '#FFFFFF', charSpacing: 4, valign: 'middle' },
    });
    push({
      text: mainTitle,
      options: { x: contentX, y: 1.6, w: contentW, h: 1.6, fontFace: 'Arial', fontSize: 46, bold: true, color: t.textPrimary, valign: 'top', lineSpacing: 48, breakLine: true },
    });
    push({
      text: sub,
      options: { x: contentX, y: 5.4, w: contentW * 0.9, h: 1.0, fontFace: 'Georgia', fontSize: 19, color: '#4A463C', valign: 'top', breakLine: true },
    });
    push({ shape: spec.RECT, x: contentX, y: 6.6, w: 2.6, h: 0.06, options: { fill: { color: t.primary } } });
    return parts;
  }

  const { overline, title, body } = s;
  const hasTextBody = Array.isArray(body) && body.includes('text');
  const excludesImage = body.includes('image');
  let textH = 1.9;

  if (overline) {
    push({
      text: overline,
      options: { x: contentX, y: 0.5, w: contentW, h: 0.3, fontFace: 'Arial', fontSize: 12, bold: true, color: t.primary, charSpacing: 3.5, breakLine: true },
    });
    push({ line: contentX, y: 0.86, w: 0.16, h: 0.05, options: { line: { color: t.primary, width: 1.5 } } });
  }
  if (mainTitle) {
    textH = 1.1;
    push({
      text: mainTitle,
      options: { x: contentX, y: overline ? 0.98 : 0.55, w: contentW, h: 0.8, fontFace: 'Arial', fontSize: 30, bold: true, color: t.textPrimary, valign: 'top', breakLine: true },
    });
  }
  if (sub) {
    push({
      text: sub,
      options: { x: contentX, y: (overline ? 1.68 : 1.32), w: contentW, h: 0.7, fontFace: 'Georgia', fontSize: 17, color: '#4A463C', valign: 'top', lineSpacing: 22, breakLine: true },
    });
    textH = 0.6;
  }

  if (hasTextBody) {
    push({
      text: 'textOnlyBody',
      options: { x: contentX, y: BODY_TOP, w: contentW, h: spec.PAGE_H - BODY_TOP - 0.75, fontFace: 'Georgia', fontSize: 16, color: t.textPrimary, valign: 'top' },
    });
  }

  const gap = 0.6;
  const hasText = !!hasTextBody;
  const leftX = contentX;
  const leftW = excludesImage ? contentW : contentW * 0.46;
  const picX = contentX + contentW * 0.54;
  const picW = contentW * 0.46;
  const isSplit = (s.type === 'photo_left' || s.type === 'photo_right') || includes(body, 'image');

  function includes(list: unknown, type: unknown): boolean {
    return list instanceof Array && list.includes(type);
  }

  if (includes(body, 'photo')) {
    const IMG_Y = 1.55;
    push({
      shape: spec.ROUND_RECT,
      x: picX - 0.08,
      y: IMG_Y - 0.06,
      w: picW + 0.16,
      h: spec.PAGE_H - IMG_Y - 0.7,
      options: { fill: { color: '#F3EEE6' }, line: { color: 'FFFFFF', width: 0 }, rectRadius: 0.1 },
    });
  }
  if (excludesImage) {
    const cols = 2;
    const gapX = 0.4;
    const colW = (leftW - gapX) / cols;
    const colGapY = 0.35;
    const startY = BODY_TOP + 0.1;
    const list = s.body.filter((b) => b !== 'image');
    list.forEach((item, idx) => {
      const col = idx % cols;
      const row = Math.floor(idx / cols);
      const bx = leftX + col * (colW + gapX);
      const by = startY + row * (1.5 + colGapY);
      parts.push({ shape: spec.ROUND_RECT, x: bx, y: by, w: colW, h: 1.5, options: { fill: { color: '#F5F1EA' }, line: { color: 'FFFFFF', width: 0 }, rectRadius: 0.08 } });
      parts.push({ shape: spec.RECT, x: bx + 0.22, y: by + 0.24, w: 0.36, h: 0.06, options: { fill: { color: t.primary } } });
      parts.push({
        text: item as string,
        options: { x: bx + 0.22, y: by + 0.44, w: colW - 0.44, h: 0.9, fontFace: 'Georgia', fontSize: 14, color: t.textPrimary, valign: 'top', lineSpacing: 18 },
      });
    });
  }
  if (includes(body, 'chart')) {
    const ch = (s as Slide).chart;
    push({
      ...(ch ?? {}),
      x: leftX,
      y: BODY_TOP,
      w: leftW,
      h: spec.PAGE_H - BODY_TOP - 1.0,
      options: Object.assign({}, (ch ?? {}).options ?? {}, spec.CHART_STYLE),
    });
    if ((s as Slide).chartNote) {
      push({
        text: (s as Slide).chartNote,
        options: { x: leftX, y: spec.PAGE_H - 0.95, w: leftW, h: 0.5, fontFace: 'Georgia', fontSize: 12, italic: true, color: t.grey, valign: 'top' },
      });
    }
  }
  if (includes(body, 'image') && !excludesImage && (s as Slide).imageUrl) {
    const IMG_Y = 1.55;
    push({
      x: picX,
      y: IMG_Y,
      w: picW,
      h: spec.PAGE_H - IMG_Y - 0.7,
      media: (s as Slide).imageUrl,
      type: image,
      sizing: { type: 'cover', w: picW, h: spec.PAGE_H - IMG_Y - 0.7 },
      altText: { title: String(title), description: String(title) },
    });
  }
  if (excludesImage && ((s as Slide).stat || (s as Slide).quote)) {
    const st = (s as Slide).stat ?? (s as Slide).quote;
    if (st) {
      push({ shape: spec.ROUND_RECT, x: picX, y: BODY_TOP, w: picW, h: spec.PAGE_H - BODY_TOP - 1.05, options: { fill: { color: t.primary.slice(1), transparency: 88 }, line: { color: t.primary, width: 1.25 }, rectRadius: 0.1 } });
      push({ text: String((s as Slide).statValue), options: { x: picX + 0.3, y: BODY_TOP + 0.32, w: picW - 0.6, h: 1.0, fontFace: 'Arial', fontSize: 62, bold: true, color: t.primary, valign: 'middle', breakLine: true } });
      const cap = (s as Slide).statLabel ?? st;
      push({ text: String(cap), options: { x: picX + 0.3, y: BODY_TOP + 1.4, w: picW - 0.6, h: 1.4, fontFace: 'Georgia', fontSize: 16, color: t.textPrimary, valign: 'top', lineSpacing: 21, breakLine: true } });
      push({
        text: '',
        options: { x: picX + 0.3, y: spec.PAGE_H - 1.7, w: picW - 0.6, h: 0.6, fontFace: 'Georgia', fontSize: 14, italic: true, color: '#4A463C' },
      });
    }
  }
  if (includes(body, 'bullets')) {
    const bl = bullets((s as Slide).bulletItems ?? [], 15);
    push({ x: leftX + 0.05, y: BODY_TOP + (sub ? -0.02 : 0.1), w: leftW - 0.1, h: spec.PAGE_H - BODY_TOP - 0.7, text: bl, valign: 'top' });
  }

  // photo_right vs photo_left: nudge layout
  if ((s as Slide).layout === 'photo_right') {
    // image on right already; nothing else
  } else if ((s as Slide).layout === 'photo_left') {
    // handled by body order
  }

  return parts;
};