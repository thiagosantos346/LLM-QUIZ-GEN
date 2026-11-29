// SPDX-License-Identifier: AGPL-3.0-only

import { PublicNotice, type IPublicNoticeRepository, type SyllabusNode } from "@/domain";
import { SyllabusExtractorService } from "../services/SyllabusExtractorService";

export interface RegisterPublicNoticeInput {
  readonly id?: string;
  readonly title: string;
  readonly rawText: string;
  readonly extractedNodes?: readonly SyllabusNode[];
}

export class RegisterPublicNoticeUseCase {
  constructor(
    private readonly notices: IPublicNoticeRepository,
    private readonly extractor: SyllabusExtractorService = new SyllabusExtractorService()
  ) {}

  async execute(input: RegisterPublicNoticeInput): Promise<PublicNotice> {
    if (!input.title.trim()) throw new Error("Informe o título do edital.");
    if (!input.rawText.trim()) throw new Error("Cole o texto do conteúdo programático.");
    const id =
      input.id?.trim() ||
      `edital-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
    const extractedNodes = input.extractedNodes ?? this.extractor.extract(input.rawText, id);
    const notice = PublicNotice.create({
      id,
      title: input.title,
      rawText: input.rawText,
      extractedNodes,
      createdAt: new Date().toISOString(),
    });
    await this.notices.save(notice);
    return notice;
  }
}
