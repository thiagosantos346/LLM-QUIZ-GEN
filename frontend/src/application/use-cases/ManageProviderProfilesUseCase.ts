// SPDX-License-Identifier: AGPL-3.0-only

import { LlmProviderProfile, type IProviderConfigRepository, type LlmProviderProfileProps } from "@/domain";

export class ManageProviderProfilesUseCase {
  constructor(private readonly repo: IProviderConfigRepository) {}

  list() {
    return this.repo.list();
  }

  async add(props: Omit<LlmProviderProfileProps, "id">): Promise<LlmProviderProfile> {
    const profile = LlmProviderProfile.create({ ...props, id: `prof-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}` });
    await this.repo.save(profile);
    if ((await this.repo.getActiveId()) === null) await this.repo.setActiveId(profile.id);
    return profile;
  }

  async update(props: LlmProviderProfileProps): Promise<LlmProviderProfile> {
    const existing = (await this.repo.list()).find((p) => p.id === props.id);
    if (!existing) throw new Error(`Profile ${props.id} not found.`);
    const profile = LlmProviderProfile.create(props);
    await this.repo.save(profile);
    return profile;
  }

  async remove(id: string): Promise<void> {
    const wasActive = (await this.repo.getActiveId()) === id;
    await this.repo.remove(id);
    if (wasActive) {
      const [first] = await this.repo.list();
      if (first) await this.repo.setActiveId(first.id);
    }
  }

  async setActive(id: string): Promise<void> {
    if (!(await this.repo.list()).some((p) => p.id === id)) throw new Error(`Profile ${id} not found.`);
    await this.repo.setActiveId(id);
  }

  async getActive(): Promise<LlmProviderProfile | null> {
    const id = await this.repo.getActiveId();
    return id ? ((await this.repo.list()).find((p) => p.id === id) ?? null) : null;
  }
}

