/** Only absolute http, https and mailto links, matching the backend allow-list. */
export function isAllowedLink(url: string): boolean {
  return /^(https?:\/\/|mailto:)/i.test(url.trim())
}
