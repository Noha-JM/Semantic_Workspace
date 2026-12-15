export type Layout =
  | 'cover'
  | 'text'
  | 'photo_right'
  | 'photo_left'
  | 'section'
  | 'chart'
  | 'split'
  | 'icon'
  | 'quote';

export type Body = ('text' | 'bullets' | 'photo' | 'image' | 'chart')[];

export interface ChartSpec {
  type: 'bar' | 'line' | 'doughnut';
  data: { name: string; labels: string[]; values: number[] }[];
  options: Record<string, unknown>;
}

export interface Slide {
  layout: Layout;
  title: string;
  mainTitle?: string;
  overline?: string;
  subtitle?: string;
  id?: string;
  body?: Body;
  stat?: string;
  statValue?: string;
  statLabel?: string;
  quote?: string;
  bulletItems?: string[];
  eyebrow?: string;
  chart?: ChartSpec;
  chartNote?: string;
  imageUrl?: string;
  icon?: string;
  type?: Layout;
}

export interface SlideSpec {
  SANS: string;
  SERIF: string;
  CREAM: string;
  DARK: string;
  BG: string;
  PAGE_W: number;
  PAGE_H: number;
  SIDEBAR_W: number;
  PAD: number;
  OVERLINE_GAP: number;
  FOOTER_Y: number;
  FOOTER_FONT_SIZE: number;
  FOOTER_H: number;
  RECT: string;
  ROUND_RECT?: string;
  IMG_PAD?: number;
  STROKE_W?: number;
  img(id: string): string;
  IDC: string;
  TEXTC: string;
  GREYC: string;
  DIMC: string;
  chart2: string[];
  CHART_STYLE?: Record<string, unknown>;
  defaultFont: string;
}

export type SlideRenderer = (slide: Slide, spec: SlideSpec) => unknown[];