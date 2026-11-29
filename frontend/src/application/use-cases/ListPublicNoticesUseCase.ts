// SPDX-License-Identifier: AGPL-3.0-only

import type { IPublicNoticeRepository, PublicNotice } from "@/domain";

export class ListPublicNoticesUseCase {
  constructor(private readonly notices: IPublicNoticeRepository) {}

  list(): Promise<readonly PublicNotice[]> {
    return this.notices.list();
  }

  findById(id: string): Promise<PublicNotice | null> {
    return this.notices.findById(id);
  }

  remove(id: string): Promise<void> {
    return this.notices.remove(id);
  }
}
