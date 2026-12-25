"""Directory refreshes are deferred without losing story updates or user locks."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from typeast.workspace.word import update_story_fields


def collection(values):
    return SimpleNamespace(Count=len(values), Item=lambda index: values[index - 1])


def directory(field):
    return SimpleNamespace(Range=SimpleNamespace(Fields=collection([field])))


class DirectoryRefreshTests(unittest.TestCase):
    def document(self, toc=(), figures=(), action=None):
        tail = SimpleNamespace(Fields=SimpleNamespace(Update=Mock()), NextStoryRange=None)
        story = SimpleNamespace(Fields=SimpleNamespace(Update=Mock(side_effect=action)), NextStoryRange=tail)
        header = SimpleNamespace(Fields=SimpleNamespace(Update=Mock()), NextStoryRange=None)
        doc = SimpleNamespace(TablesOfContents=collection(toc), TablesOfFigures=collection(figures),
                              StoryRanges=[story, header])
        return doc, [story, tail, header]

    def test_defers_directories_preserves_existing_locks_and_updates_all_stories(self):
        toc = SimpleNamespace(Type=13, Locked=False)
        figures = SimpleNamespace(Type=13, Locked=False)
        already_locked = SimpleNamespace(Type=13, Locked=True)
        def check_locks():
            self.assertTrue(toc.Locked)
            self.assertTrue(figures.Locked)
            self.assertTrue(already_locked.Locked)
        doc, stories = self.document([directory(toc)], [directory(figures), directory(already_locked)], check_locks)
        update_story_fields(doc)
        self.assertFalse(toc.Locked)
        self.assertFalse(figures.Locked)
        self.assertTrue(already_locked.Locked)
        for story in stories:
            story.Fields.Update.assert_called_once_with()

    def test_restores_locks_if_story_update_fails(self):
        field = SimpleNamespace(Type=13, Locked=False)
        doc, _ = self.document([directory(field)], action=RuntimeError('Word failed'))
        with self.assertRaisesRegex(RuntimeError, 'Word failed'):
            update_story_fields(doc)
        self.assertFalse(field.Locked)

    def test_directory_lookup_failure_restores_already_changed_locks(self):
        field = SimpleNamespace(Type=13, Locked=False)
        doc, stories = self.document([directory(field)])
        doc.TablesOfFigures = SimpleNamespace(Count=1, Item=Mock(side_effect=RuntimeError('lookup failed')))
        with self.assertRaisesRegex(RuntimeError, 'lookup failed'):
            update_story_fields(doc)
        self.assertFalse(field.Locked)
        for story in stories:
            story.Fields.Update.assert_not_called()

    def test_shared_field_in_two_collections_is_restored(self):
        field = SimpleNamespace(Type=13, Locked=False)
        item = directory(field)
        doc, _ = self.document([item], [item])
        update_story_fields(doc)
        self.assertFalse(field.Locked)

    def test_unknown_or_empty_directory_ranges_keep_normal_refresh(self):
        field = SimpleNamespace(Type=3, Locked=False)
        empty = SimpleNamespace(Range=SimpleNamespace(Fields=collection([])))
        def check_unlocked():
            self.assertFalse(field.Locked)
        doc, stories = self.document([directory(field), empty], action=check_unlocked)
        update_story_fields(doc)
        for story in stories:
            story.Fields.Update.assert_called_once_with()

    def test_no_directories_still_updates_every_story(self):
        doc, stories = self.document()
        update_story_fields(doc)
        for story in stories:
            story.Fields.Update.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
