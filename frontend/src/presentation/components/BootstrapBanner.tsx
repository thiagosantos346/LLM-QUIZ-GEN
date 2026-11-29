// SPDX-License-Identifier: AGPL-3.0-only

export interface BootstrapBannerProps {
  readonly examTarget?: string;
}

export function BootstrapBanner({ examTarget = "TCE-GO" }: BootstrapBannerProps) {
  return (
    <section
      aria-label="Plataforma de Engenharia de Questões"
      className="mx-auto flex max-w-3xl flex-col gap-4 rounded-2xl border border-zinc-200 bg-white p-8 shadow-sm dark:border-zinc-800 dark:bg-zinc-950"
    >
      <span className="w-fit rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300">
        Etapa 0 · Clean Architecture Ready
      </span>
      <h1 className="text-2xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-50">
        Engenharia de Questões e Simulados
      </h1>
      <p className="text-sm leading-relaxed text-zinc-600 dark:text-zinc-400">
        Plataforma agnóstica de estudo e geração de simulados para concursos públicos.
        Base inicial configurada para <strong>{examTarget}</strong>.
      </p>
    </section>
  );
}
