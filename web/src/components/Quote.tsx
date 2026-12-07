import './Quote.css'

/** The sentence an answer came from, with the answer marked where the quote states it word for word. */
export function Quote({ text, value }: { text: string; value: string }) {
  const at = value ? text.toLowerCase().indexOf(value.toLowerCase()) : -1
  return (
    <blockquote className="quote">
      “{at < 0 ? text : (
        <>
          {text.slice(0, at)}
          <mark>{text.slice(at, at + value.length)}</mark>
          {text.slice(at + value.length)}
        </>
      )}”
    </blockquote>
  )
}
