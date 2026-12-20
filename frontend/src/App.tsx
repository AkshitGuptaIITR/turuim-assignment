import Conversation from './components/Conversation'
import ItemList from './components/ItemList'
import QuestionForm from './components/QuestionForm'
import SaveForm from './components/SaveForm'
import { useChat } from './hooks/useChat'
import { useItems } from './hooks/useItems'

export default function App() {
  const { items, loadError, load, save, retry } = useItems()
  const { messages, ask } = useChat()

  return (
    <main className="mx-auto max-w-6xl space-y-6 p-4 sm:p-6">
      <h1 className="text-2xl font-semibold">AI Knowledge Inbox</h1>
      {/* On a narrow screen these stack in this order. On a wide one, questions get their own column. */}
      <div className="grid gap-8 lg:grid-cols-2 lg:grid-rows-[auto_1fr]">
        <section aria-labelledby="save-heading" className="min-w-0 space-y-3">
          <h2 id="save-heading" className="heading">
            Save something
          </h2>
          <SaveForm onSave={save} />
        </section>
        <section aria-labelledby="ask-heading" className="min-w-0 space-y-3 lg:col-start-2 lg:row-span-2 lg:row-start-1">
          <h2 id="ask-heading" className="heading">
            Ask a question
          </h2>
          <QuestionForm onAsk={ask} />
          <Conversation messages={messages} />
        </section>
        <section aria-labelledby="items-heading" className="min-w-0 space-y-3">
          <h2 id="items-heading" className="heading">
            Saved items
          </h2>
          <ItemList items={items} loadError={loadError} onReload={() => void load()} onRetry={retry} />
        </section>
      </div>
    </main>
  )
}
