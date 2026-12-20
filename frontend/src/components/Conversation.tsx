import type { Message, Source } from '../api/types'
import type { OpenedItem } from './ItemDialog'
import SourceCard from './SourceCard'

type Props = { messages: Message[]; onOpen: (item: OpenedItem) => void }

export default function Conversation({ messages, onOpen }: Props) {
  if (messages.length === 0) {
    return <p className="text-slate-600">Answers come only from what you’ve saved, and show their sources.</p>
  }
  return (
    <ol className="space-y-6">
      {messages.toReversed().map((message) => (
        <li key={message.id} className="space-y-3 rounded border border-slate-200 bg-white p-4">
          <h3 className="font-medium wrap-anywhere">{message.question}</h3>
          <p className={`whitespace-pre-line wrap-anywhere ${message.answered ? '' : 'text-slate-600'}`}>
            <AnswerText message={message} />
          </p>
          {message.sources.length > 0 && (
            <>
              <h4 className="text-sm font-medium">Sources</h4>
              <ol className="space-y-2">
                {message.sources.map((source) => (
                  <SourceCard key={source.number} id={sourceId(message, source)} source={source} onOpen={onOpen} />
                ))}
              </ol>
            </>
          )}
        </li>
      ))}
    </ol>
  )
}

/** Turns each marker, such as [1], into a link to its source below. */
function AnswerText({ message }: { message: Message }) {
  return message.answer.split(/(\[\d+\])/).map((part, index) => {
    const source = message.sources.find((source) => part === `[${source.number}]`)
    if (!source) return part
    return (
      <a key={index} href={`#${sourceId(message, source)}`} aria-label={`Source ${source.number}`} className="link">
        {part}
      </a>
    )
  })
}

function sourceId(message: Message, source: Source): string {
  return `message-${message.id}-source-${source.number}`
}
