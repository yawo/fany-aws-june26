interface Props {
  text: string;
}

export function Tooltip({ text }: Props) {
  return (
    <span className="fany-tooltip-wrapper">
      <span className="fany-tooltip-trigger" tabIndex={0} aria-label={text}>?</span>
      <span className="fany-tooltip-content" role="tooltip">{text}</span>
    </span>
  );
}
