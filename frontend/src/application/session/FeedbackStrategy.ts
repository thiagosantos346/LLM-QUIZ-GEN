// SPDX-License-Identifier: AGPL-3.0-only

import type { FeedbackMode } from "@/domain";

export interface FeedbackState {
  readonly confirmed: boolean;
  readonly finished: boolean;
}

/** Strategy: decides when correctness information may be exposed to the candidate. */
export interface IFeedbackStrategy {
  readonly mode: FeedbackMode;
  /** Whether each answer must be explicitly confirmed (and then locked). */
  readonly requiresConfirmation: boolean;
  isFeedbackVisible(state: FeedbackState): boolean;
}

export class ImmediateFeedbackStrategy implements IFeedbackStrategy {
  readonly mode = "immediate" as const;
  readonly requiresConfirmation = true;
  isFeedbackVisible(s: FeedbackState): boolean {
    return s.confirmed || s.finished;
  }
}

export class EndOfExamFeedbackStrategy implements IFeedbackStrategy {
  readonly mode = "end_of_exam" as const;
  readonly requiresConfirmation = false;
  isFeedbackVisible(s: FeedbackState): boolean {
    return s.finished;
  }
}

export const feedbackStrategyFor = (mode: FeedbackMode): IFeedbackStrategy =>
  mode === "immediate" ? new ImmediateFeedbackStrategy() : new EndOfExamFeedbackStrategy();
