import { useNavigate } from 'react-router-dom'
import { useToast } from '@/components/ui/toast'
import { errorMessage } from '@/lib/api'
import { useAsk } from './ask'
import { useCreateSession } from './queries'

/** Create a thread, open it, and ask the first question (streams into the thread view). */
export function useStartThread() {
  const navigate = useNavigate()
  const create = useCreateSession()
  const { ask } = useAsk()
  const { toast } = useToast()
  const start = async (question: string) => {
    try {
      const s = await create.mutateAsync(undefined)
      navigate(`/app/s/${s.session_id}`)
      void ask(s.session_id, question)
    } catch (e) {
      toast({ tone: 'error', title: "Couldn't start a thread", description: errorMessage(e) })
    }
  }
  return { start, starting: create.isPending }
}
