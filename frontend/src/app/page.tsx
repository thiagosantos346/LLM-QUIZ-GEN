// SPDX-License-Identifier: AGPL-3.0-only

import { BootstrapBanner } from "@/presentation";

export default function Home() {
  return (
    <main className="flex min-h-screen flex-1 items-center justify-center bg-zinc-50 p-6 dark:bg-black">
      <BootstrapBanner examTarget="TCE-GO" />
    </main>
  );
}
