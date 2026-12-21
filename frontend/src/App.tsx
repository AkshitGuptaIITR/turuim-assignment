import { useCallback, useState } from 'react'
import ClearChatButton from './components/ClearChatButton'
import Conversation from './components/Conversation'
import ItemDialog, { type OpenedItem } from './components/ItemDialog'
import ItemList from './components/ItemList'
import LoadError from './components/LoadError'
import QuestionForm from './components/QuestionForm'
import SaveForm from './components/SaveForm'
import { useChat } from './hooks/useChat'
import { useItems } from './hooks/useItems'
import { useLiveUpdates } from './hooks/useLiveUpdates'

export default function App() {
  // Initial loading is driven by useLiveUpdates (when /events opens, or fails to) to avoid
  // duplicate requests alongside SSE onopen and React StrictMode remounts.
  const { items, loadError, load, update, save, retry } = useItems(false)
  const chat = useChat(false)
  const loadChat = chat.load
  const reload = useCallback(() => {
    void load()
    void loadChat()
  }, [load, loadChat])
  const { connected } = useLiveUpdates(reload, update)
  const [opened, setOpened] = useState<OpenedItem | null>(null)
  const processing = items?.filter((item) => item.status === 'processing').length ?? 0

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
          {processing > 0 && (
            <p className="text-sm text-amber-900">
              {processing === 1 ? '1 item is' : `${processing} items are`} still processing, so answers can’t use{' '}
              {processing === 1 ? 'it' : 'them'} yet.
            </p>
          )}
          <QuestionForm onAsk={chat.ask} />
          {chat.loadError && <LoadError message={chat.loadError} onReload={() => void chat.load()} />}
          {!chat.loaded && !chat.loadError && <p className="text-slate-600">Loading…</p>}
          {chat.messages.length > 0 && <ClearChatButton onClear={chat.clear} />}
          {(chat.loaded || chat.messages.length > 0) && <Conversation messages={chat.messages} onOpen={setOpened} />}
        </section>
        <section aria-labelledby="items-heading" className="min-w-0 space-y-3">
          <h2 id="items-heading" className="heading">
            Saved items
          </h2>
          {!connected && !loadError && (
            <p role="status" className="text-sm text-amber-900">
              Live updates are paused. Reconnecting…
            </p>
          )}
          <ItemList
            items={items}
            loadError={loadError}
            onReload={() => void load()}
            onRetry={retry}
            onOpen={setOpened}
          />
        </section>
      </div>
      {opened && <ItemDialog opened={opened} onClose={() => setOpened(null)} />}
    </main>
  )
}
