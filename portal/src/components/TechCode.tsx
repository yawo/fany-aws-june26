/** Technical code shown muted in parentheses next to its human label,
 *  so partners read plain language and experts keep the exact code. */
export default function TechCode({ code }: { code?: string | null }) {
  if (!code) return null;
  return (
    <span className="fany-tech-code" title={`Technical code: ${code}`}>
      {" "}({code})
    </span>
  );
}
