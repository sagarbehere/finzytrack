// Types for scripts/e2e-serve.mjs, so its unit test can import it under the strict tsconfig.
export declare function vitePort(text: string): number | null
export declare function readyLine(port: number): string
export declare function warmUp(
  url: string,
  options?: { fetch?: (url: string) => Promise<{ status: number }>; pause?: () => Promise<void> },
): Promise<void>
