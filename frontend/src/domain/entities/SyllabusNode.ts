// SPDX-License-Identifier: AGPL-3.0-only

export interface SyllabusNodeProps {
  readonly id: string;
  readonly title: string;
  readonly children?: readonly SyllabusNode[];
}

/** Entity: node of the syllabus tree ("knowledge pyramid"). */
export class SyllabusNode {
  readonly id: string;
  readonly title: string;
  readonly children: readonly SyllabusNode[];

  constructor(props: SyllabusNodeProps) {
    if (!props.id.trim()) throw new Error("Syllabus node id is required.");
    this.id = props.id;
    this.title = props.title;
    this.children = props.children ?? [];
  }

  get isLeaf(): boolean {
    return this.children.length === 0;
  }

  /** Ids of this node and every descendant. */
  collectIds(): readonly string[] {
    return [this.id, ...this.children.flatMap((c) => c.collectIds())];
  }

  find(id: string): SyllabusNode | null {
    if (this.id === id) return this;
    for (const child of this.children) {
      const hit = child.find(id);
      if (hit) return hit;
    }
    return null;
  }

  /** Expands selected ids so that choosing a parent also selects all descendants. */
  static expandSelection(roots: readonly SyllabusNode[], selected: readonly string[]): ReadonlySet<string> {
    const result = new Set<string>();
    for (const id of selected) {
      for (const root of roots) {
        const node = root.find(id);
        if (node) node.collectIds().forEach((i) => result.add(i));
      }
    }
    return result;
  }
}
