// SPDX-License-Identifier: AGPL-3.0-only

import { FakeQuestionGeneratorGateway } from "@/infrastructure";
import { createServices, type AppServices, type CreateServicesOptions } from "@/presentation";
import { SEED_JUSTIFICATIONS, SYLLABUS_TREE, seedProviderProfiles, seedQuestions } from "./seed";
import { seedExamAttempts, seedPublicNotices } from "./tceGoTiNotice";

export function createSeededTestServices(overrides: CreateServicesOptions = {}): AppServices {
  return createServices({
    latencyMs: 0,
    persist: false,
    useHttp: false,
    seedQuestions: seedQuestions(),
    seedSyllabus: SYLLABUS_TREE,
    seedNotices: seedPublicNotices(),
    seedAttempts: seedExamAttempts(),
    seedProfiles: seedProviderProfiles(),
    fakeGateway: new FakeQuestionGeneratorGateway({
      latencyMs: 0,
      justifications: SEED_JUSTIFICATIONS,
    }),
    ...overrides,
  });
}
