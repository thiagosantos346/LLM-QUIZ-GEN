// SPDX-License-Identifier: AGPL-3.0-only

import type { SyllabusNode } from "./SyllabusNode";

export interface PublicNoticeProps {
  readonly id: string;
  readonly title: string;
  readonly rawText: string;
  readonly extractedNodes: readonly SyllabusNode[];
  readonly createdAt: string;
}

/** Entity: a concurso public notice (edital) with its extracted syllabus tree. */
export class PublicNotice {
  readonly id: string;
  readonly title: string;
  readonly rawText: string;
  readonly extractedNodes: readonly SyllabusNode[];
  readonly createdAt: string;

  private constructor(p: PublicNoticeProps) {
    this.id = p.id;
    this.title = p.title;
    this.rawText = p.rawText;
    this.extractedNodes = p.extractedNodes;
    this.createdAt = p.createdAt;
  }

  static create(props: PublicNoticeProps): PublicNotice {
    if (!props.id.trim()) throw new Error("PublicNotice id is required.");
    if (!props.title.trim()) throw new Error("PublicNotice title is required.");
    if (!props.rawText.trim()) throw new Error("PublicNotice rawText cannot be empty.");
    return new PublicNotice({
      ...props,
      title: props.title.trim(),
    });
  }

  findNode(id: string): SyllabusNode | null {
    for (const root of this.extractedNodes) {
      const hit = root.find(id);
      if (hit) return hit;
    }
    return null;
  }

  withNodes(extractedNodes: readonly SyllabusNode[]): PublicNotice {
    return PublicNotice.create({
      id: this.id,
      title: this.title,
      rawText: this.rawText,
      extractedNodes,
      createdAt: this.createdAt,
    });
  }
}
