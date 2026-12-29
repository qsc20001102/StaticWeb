export interface Theme {
  mobile: number;
  tablet: number;
  classes: Record<string, Block["style_overrides"]>;
  tokens: Record<string, string>;
}
export interface Block {
  states?: Record<string, Record<string, Record<string, string | number>>>;
  id: string;
  type: string;
  name?: string;
  props: Record<string, string | number>;
  classes: string[];
  style_overrides: Record<string, Record<string, string | number>>;
  children: Block[];
}
export interface PageDoc {
  theme?: Theme;
  schema_version: number;
  document_id: string;
  root: Pick<Block, "id" | "type" | "children">;
}
