import { EditorContent, useEditor, useEditorState } from '@tiptap/react'
import type { Editor } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import { useEffect } from 'react'
import { isAllowedLink } from '../lib/links'

interface Props {
  /** HTML to show. Changes from outside replace the content (e.g. a co-editor's edit). */
  value: string
  onChange: (html: string) => void
  onFocus?: () => void
  onBlur?: () => void
  editable?: boolean
  label: string
}

/**
 * Tiptap rich-text editor with a small toolbar.
 *
 * Output is HTML limited to what the backend sanitiser keeps (headings 1–3,
 * bold, italic, underline, strike, lists, quote, code, links). The backend
 * still cleans everything it receives; this only keeps the UI honest.
 */
export function RichTextEditor({
  value,
  onChange,
  onFocus,
  onBlur,
  editable = true,
  label,
}: Props) {
  const editor = useEditor({
    extensions: [
      StarterKit.configure({
        heading: { levels: [1, 2, 3] },
        link: {
          openOnClick: false,
          autolink: true,
          defaultProtocol: 'https',
          protocols: ['http', 'https', 'mailto'],
          isAllowedUri: (url) => isAllowedLink(url),
        },
      }),
    ],
    content: value,
    editable,
    editorProps: {
      attributes: { 'aria-label': label, 'aria-multiline': 'true', role: 'textbox' },
    },
    onUpdate: ({ editor: e }) => onChange(e.isEmpty ? '' : e.getHTML()),
    onFocus: () => onFocus?.(),
    onBlur: () => onBlur?.(),
  })

  // Apply outside changes without echoing them back as a local edit.
  useEffect(() => {
    if (!editor) return
    const current = editor.isEmpty ? '' : editor.getHTML()
    if (value !== current) editor.commands.setContent(value || '', { emitUpdate: false })
  }, [editor, value])

  useEffect(() => {
    editor?.setEditable(editable)
  }, [editor, editable])

  return (
    <div className="rte">
      {editable && editor && <Toolbar editor={editor} />}
      <EditorContent editor={editor} className="rte-content" />
    </div>
  )
}

function Toolbar({ editor }: { editor: Editor }) {
  const state = useEditorState({
    editor,
    selector: ({ editor: e }) => ({
      h2: e.isActive('heading', { level: 2 }),
      h3: e.isActive('heading', { level: 3 }),
      bold: e.isActive('bold'),
      italic: e.isActive('italic'),
      underline: e.isActive('underline'),
      strike: e.isActive('strike'),
      bullet: e.isActive('bulletList'),
      ordered: e.isActive('orderedList'),
      quote: e.isActive('blockquote'),
      code: e.isActive('code'),
      link: e.isActive('link'),
    }),
  })

  const setLink = () => {
    const previous = editor.getAttributes('link').href as string | undefined
    const url = window.prompt('Link address (https://… or mailto:…)', previous ?? 'https://')
    if (url === null) return
    if (url.trim() === '') {
      editor.chain().focus().extendMarkRange('link').unsetLink().run()
      return
    }
    if (!isAllowedLink(url)) {
      window.alert('Only http, https and mailto links are allowed.')
      return
    }
    editor.chain().focus().extendMarkRange('link').setLink({ href: url.trim() }).run()
  }

  const buttons: { label: string; text: string; active: boolean; run: () => void }[] = [
    {
      label: 'Heading 2',
      text: 'H2',
      active: state.h2,
      run: () => editor.chain().focus().toggleHeading({ level: 2 }).run(),
    },
    {
      label: 'Heading 3',
      text: 'H3',
      active: state.h3,
      run: () => editor.chain().focus().toggleHeading({ level: 3 }).run(),
    },
    {
      label: 'Bold',
      text: 'B',
      active: state.bold,
      run: () => editor.chain().focus().toggleBold().run(),
    },
    {
      label: 'Italic',
      text: 'I',
      active: state.italic,
      run: () => editor.chain().focus().toggleItalic().run(),
    },
    {
      label: 'Underline',
      text: 'U',
      active: state.underline,
      run: () => editor.chain().focus().toggleUnderline().run(),
    },
    {
      label: 'Strikethrough',
      text: 'S',
      active: state.strike,
      run: () => editor.chain().focus().toggleStrike().run(),
    },
    {
      label: 'Bulleted list',
      text: '• List',
      active: state.bullet,
      run: () => editor.chain().focus().toggleBulletList().run(),
    },
    {
      label: 'Numbered list',
      text: '1. List',
      active: state.ordered,
      run: () => editor.chain().focus().toggleOrderedList().run(),
    },
    {
      label: 'Quote',
      text: '❝',
      active: state.quote,
      run: () => editor.chain().focus().toggleBlockquote().run(),
    },
    {
      label: 'Inline code',
      text: '</>',
      active: state.code,
      run: () => editor.chain().focus().toggleCode().run(),
    },
    { label: 'Link', text: '🔗', active: state.link, run: setLink },
  ]

  return (
    <div className="rte-toolbar" role="toolbar" aria-label="Formatting">
      {buttons.map((b) => (
        <button
          key={b.label}
          type="button"
          title={b.label}
          aria-label={b.label}
          aria-pressed={b.active}
          className={b.active ? 'active' : ''}
          onMouseDown={(e) => e.preventDefault()}
          onClick={b.run}
        >
          {b.text}
        </button>
      ))}
    </div>
  )
}
