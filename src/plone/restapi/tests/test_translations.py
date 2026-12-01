from plone import api
from plone.app.multilingual.dx.interfaces import ILanguageIndependentField
from plone.app.multilingual.interfaces import IPloneAppMultilingualInstalled
from plone.app.multilingual.interfaces import ITranslationManager
from plone.app.testing import login
from plone.app.testing import SITE_OWNER_NAME
from plone.app.testing import SITE_OWNER_PASSWORD
from plone.dexterity.fti import DexterityFTI
from plone.dexterity.utils import createContentInContainer
from plone.namedfile.file import NamedBlobFile
from plone.restapi import HAS_MULTILINGUAL
from plone.restapi.bbb import ILanguage
from plone.restapi.testing import PLONE_RESTAPI_DX_FUNCTIONAL_TESTING
from plone.restapi.testing import PLONE_RESTAPI_DX_PAM_FUNCTIONAL_TESTING
from plone.restapi.testing import PLONE_RESTAPI_DX_PAM_INTEGRATION_TESTING
from plone.supermodel import model
from zope import schema
from zope.component import getMultiAdapter
from zope.interface import alsoProvides
from zope.interface import noLongerProvides

import requests
import transaction
import unittest


class ISharedFieldsSchema(model.Schema):
    """Two language-independent fields, one of them required, and one that
    each translation has its own value for."""

    shared_text = schema.TextLine(title="Shared", required=False)

    shared_required = schema.TextLine(title="Shared and required", required=True)

    own_text = schema.TextLine(title="Translated", required=False)


alsoProvides(ISharedFieldsSchema["shared_text"], ILanguageIndependentField)
alsoProvides(ISharedFieldsSchema["shared_required"], ILanguageIndependentField)


class TestTranslationInfo(unittest.TestCase):
    layer = PLONE_RESTAPI_DX_PAM_INTEGRATION_TESTING

    def setUp(self):
        if not HAS_MULTILINGUAL:
            return self.skipTest("The plone.app.multilingual is not installed")

        self.portal = self.layer["portal"]
        self.request = self.layer["request"]
        alsoProvides(self.layer["request"], IPloneAppMultilingualInstalled)
        login(self.portal, SITE_OWNER_NAME)
        self.en_content = createContentInContainer(
            self.portal["en"], "Document", title="Test document"
        )
        self.es_content = createContentInContainer(
            self.portal["es"], "Document", title="Test document"
        )
        ITranslationManager(self.en_content).register_translation("es", self.es_content)

    def test_translation_info_includes_translations(self):
        tinfo = getMultiAdapter(
            (self.en_content, self.request),
            name="GET_application_json_@translations",
        )

        info = tinfo.reply()
        self.assertIn("items", info)
        self.assertEqual(1, len(info["items"]))

    def test_correct_translation_information(self):
        tinfo = getMultiAdapter(
            (self.en_content, self.request),
            name="GET_application_json_@translations",
        )

        info = tinfo.reply()
        tinfo_es = info["items"][0]
        self.assertEqual(self.es_content.absolute_url(), tinfo_es["@id"])
        self.assertEqual(
            ILanguage(self.es_content).get_language(), tinfo_es["language"]
        )

    def test_translation_info_includes_root_translations(self):
        tinfo = getMultiAdapter(
            (self.en_content, self.request),
            name="GET_application_json_@translations",
        )

        info = tinfo.reply()
        self.assertIn("root", info)
        self.assertEqual(4, len(info["root"]))


class TestLinkContentsAsTranslations(unittest.TestCase):
    layer = PLONE_RESTAPI_DX_PAM_FUNCTIONAL_TESTING

    def setUp(self):
        if not HAS_MULTILINGUAL:
            return self.skipTest("The plone.app.multilingual is not installed")

        self.portal = self.layer["portal"]
        self.request = self.layer["request"]
        alsoProvides(self.layer["request"], IPloneAppMultilingualInstalled)
        login(self.portal, SITE_OWNER_NAME)
        self.en_content = createContentInContainer(
            self.portal["en"], "Document", title="Test document"
        )
        self.es_content = createContentInContainer(
            self.portal["es"], "Document", title="Test document"
        )
        transaction.commit()

    def test_translation_linking_by_url(self):
        response = requests.post(
            f"{self.en_content.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={"id": self.es_content.absolute_url()},
        )
        self.assertEqual(201, response.status_code)
        transaction.begin()
        manager = ITranslationManager(self.en_content)
        for language, translation in manager.get_translations():
            if language == ILanguage(self.es_content).get_language():
                self.assertEqual(translation, self.es_content)

    def test_translation_linking_by_path(self):
        response = requests.post(
            f"{self.en_content.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={"id": "/es/test-document"},
        )
        self.assertEqual(201, response.status_code)
        transaction.begin()
        manager = ITranslationManager(self.en_content)
        for language, translation in manager.get_translations():
            if language == ILanguage(self.es_content).get_language():
                self.assertEqual(translation, self.es_content)

    def test_translation_linking_by_uid(self):
        response = requests.post(
            f"{self.en_content.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={"id": self.es_content.UID()},
        )
        self.assertEqual(201, response.status_code)
        transaction.begin()
        manager = ITranslationManager(self.en_content)
        for language, translation in manager.get_translations():
            if language == ILanguage(self.es_content).get_language():
                self.assertEqual(translation, self.es_content)

    def test_calling_endpoint_without_id_gives_400(self):
        response = requests.post(
            f"{self.en_content.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={},
        )
        self.assertEqual(400, response.status_code)

    def test_calling_with_an_already_translated_content_gives_400(self):
        ITranslationManager(self.en_content).register_translation("es", self.es_content)
        transaction.commit()
        response = requests.post(
            f"{self.en_content.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={"id": self.es_content.absolute_url()},
        )
        self.assertEqual(400, response.status_code)

    def test_calling_with_inexistent_content_gives_400(self):
        response = requests.post(
            f"{self.en_content.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={"id": "http://this-content-does-not-exist"},
        )
        self.assertEqual(400, response.status_code)

    def test_get_translations_on_content_with_no_permissions(self):
        response = requests.post(
            f"{self.en_content.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={"id": self.es_content.absolute_url()},
        )
        self.assertEqual(201, response.status_code)
        api.content.transition(self.en_content, "publish")
        transaction.commit()

        response = requests.get(
            f"{self.en_content.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
        )

        self.assertEqual(200, response.status_code)
        response = response.json()
        self.assertTrue(len(response["items"]) == 0)

    def test_link_translation_with_an_already_translated_content_returns_400(
        self,
    ):
        ITranslationManager(self.en_content).register_translation("es", self.es_content)
        transaction.commit()
        response = requests.post(
            f"{self.en_content.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={"id": self.es_content.absolute_url()},
        )
        self.assertEqual(400, response.status_code)
        self.assertEqual(
            response.json()["error"]["message"],
            "Source already translated into language es",
        )

    def test_link_translation_with_target_already_linked_to_other_object_returns_400(
        self,
    ):
        self.en_content_2 = createContentInContainer(
            self.portal["en"], "Document", title="Test document 2"
        )
        ITranslationManager(self.en_content_2).register_translation(
            "es", self.es_content
        )
        transaction.commit()
        response = requests.post(
            f"{self.en_content.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={"id": self.es_content.absolute_url()},
        )
        self.assertEqual(400, response.status_code)
        self.assertEqual(
            response.json()["error"]["message"],
            "Target already translated into language es",
        )

    def test_link_translation_with_LFRs_not_possible_since_they_are_protected_returns_400(
        self,
    ):
        response = requests.post(
            f"{self.es_content.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={"id": self.portal["en"].absolute_url()},
        )
        self.assertEqual(400, response.status_code)
        self.assertEqual(
            response.json()["error"]["message"],
            "Language Root Folders can only be linked between each other",
        )


class TestUnLinkContentTranslations(unittest.TestCase):
    layer = PLONE_RESTAPI_DX_PAM_FUNCTIONAL_TESTING

    def setUp(self):
        if not HAS_MULTILINGUAL:
            return self.skipTest("The plone.app.multilingual is not installed")

        self.portal = self.layer["portal"]
        self.request = self.layer["request"]
        alsoProvides(self.layer["request"], IPloneAppMultilingualInstalled)
        login(self.portal, SITE_OWNER_NAME)
        self.en_content = createContentInContainer(
            self.portal["en"], "Document", title="Test document"
        )
        self.es_content = createContentInContainer(
            self.portal["es"], "Document", title="Test document"
        )
        ITranslationManager(self.en_content).register_translation("es", self.es_content)
        transaction.commit()

    def test_translation_unlinking_succeeds(self):
        response = requests.delete(
            f"{self.en_content.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={"language": "es"},
        )
        self.assertEqual(204, response.status_code)
        transaction.begin()
        manager = ITranslationManager(self.en_content)
        self.assertNotIn(
            ILanguage(self.es_content).get_language(),
            list(manager.get_translations()),
        )

    def test_calling_endpoint_without_language_gives_400(self):
        response = requests.delete(
            f"{self.en_content.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={},
        )
        self.assertEqual(400, response.status_code)

    def test_calling_with_an_untranslated_content_gives_400(self):
        ITranslationManager(self.en_content).remove_translation("es")
        transaction.commit()
        response = requests.delete(
            f"{self.en_content.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={"language": "es"},
        )
        self.assertEqual(400, response.status_code)

    def test_translation_unlinking_a_LRF_errors(self):
        response = requests.delete(
            f"{self.portal['en'].absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={"language": "es"},
        )
        self.assertEqual(400, response.status_code)
        self.assertEqual(
            response.json()["error"]["message"],
            "Language Root Folders cannot be unlinked",
        )


class TestCreateContentsAsTranslations(unittest.TestCase):
    layer = PLONE_RESTAPI_DX_PAM_FUNCTIONAL_TESTING

    def setUp(self):
        if not HAS_MULTILINGUAL:
            return self.skipTest("The plone.app.multilingual is not installed")

        self.portal = self.layer["portal"]
        self.request = self.layer["request"]
        alsoProvides(self.layer["request"], IPloneAppMultilingualInstalled)
        login(self.portal, SITE_OWNER_NAME)
        self.es_content = createContentInContainer(
            self.portal["es"], "Document", title="Test document"
        )
        transaction.commit()

    def test_post_to_folder_creates_document_translated(self):
        response = requests.post(
            f"{self.portal.absolute_url()}/de",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={
                "@type": "Document",
                "id": "mydocument",
                "title": "My Document DE",
                "translation_of": self.es_content.UID(),
                "language": "de",
            },
        )
        self.assertEqual(201, response.status_code)
        transaction.commit()

        manager = ITranslationManager(self.es_content)

        self.assertTrue("de" in manager.get_translations())
        self.assertEqual("My Document DE", manager.get_translations()["de"].title)

        self.assertEqual("Document", response.json().get("@type"))
        self.assertEqual("mydocument", response.json().get("id"))
        self.assertEqual("My Document DE", response.json().get("title"))


class TestCreateTranslationsWithLanguageIndependentFields(unittest.TestCase):
    """A translation created over REST gets its source's language-independent
    fields, as one created by plone.app.multilingual's own add form does: the
    source's values, whatever the request sends for them."""

    layer = PLONE_RESTAPI_DX_PAM_FUNCTIONAL_TESTING

    def setUp(self):
        if not HAS_MULTILINGUAL:
            return self.skipTest("The plone.app.multilingual is not installed")

        self.portal = self.layer["portal"]
        alsoProvides(self.layer["request"], IPloneAppMultilingualInstalled)
        login(self.portal, SITE_OWNER_NAME)

        fti = DexterityFTI("SharedDocument")
        self.portal.portal_types._setObject("SharedDocument", fti)
        fti.klass = "plone.dexterity.content.Item"
        fti.schema = "plone.restapi.tests.test_translations.ISharedFieldsSchema"
        fti.behaviors = ("plone.translatable",)

        # File's own field, marked the way a site marks it language independent.
        file_field = self.portal.portal_types["File"].lookupSchema()["file"]
        alsoProvides(file_field, ILanguageIndependentField)
        self.addCleanup(noLongerProvides, file_field, ILanguageIndependentField)

        self.es_document = createContentInContainer(
            self.portal["es"],
            "SharedDocument",
            title="Documento",
            shared_text="Shared",
            shared_required="Required",
            own_text="Propio",
        )
        self.es_file = createContentInContainer(
            self.portal["es"],
            "File",
            title="Informe",
            file=NamedBlobFile(
                data=b"%PDF-1.4 the report",
                filename="report.pdf",
                contentType="application/pdf",
            ),
        )
        transaction.commit()

    def post_translation(self, source, **data):
        response = requests.post(
            f"{self.portal.absolute_url()}/de",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
            json={
                "@type": source.portal_type,
                "title": "Übersetzung",
                "translation_of": source.UID(),
                "language": "de",
                **data,
            },
        )
        transaction.commit()
        return response

    def translation_of(self, source):
        return ITranslationManager(source).get_translation("de")

    def download(self, obj):
        return requests.get(
            f"{obj.absolute_url()}/@@download/file",
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
        )

    def test_required_language_independent_field_left_out_is_created(self):
        response = self.post_translation(self.es_document)

        self.assertEqual(201, response.status_code, response.text)

    def test_language_independent_fields_come_from_the_source(self):
        self.post_translation(self.es_document)

        translation = self.translation_of(self.es_document)
        self.assertIsNotNone(translation)
        self.assertEqual("Shared", translation.shared_text)
        self.assertEqual("Required", translation.shared_required)
        # A field that isn't language independent is not copied.
        self.assertIsNone(translation.own_text)

    def test_posted_values_for_language_independent_fields_do_not_win(self):
        response = self.post_translation(
            self.es_document,
            shared_text="Anders",
            shared_required="Anders",
            own_text="Eigen",
        )

        self.assertEqual(201, response.status_code, response.text)
        translation = self.translation_of(self.es_document)
        self.assertEqual("Shared", translation.shared_text)
        self.assertEqual("Required", translation.shared_required)
        self.assertEqual("Eigen", translation.own_text)

    def test_translated_file_shares_the_source_file(self):
        response = self.post_translation(self.es_file)

        self.assertEqual(201, response.status_code, response.text)
        translation = self.translation_of(self.es_file)
        # The same file object, so its blob is stored once.
        self.assertEqual(self.es_file.file._p_oid, translation.file._p_oid)
        download = self.download(translation)
        self.assertEqual(200, download.status_code)
        self.assertEqual(b"%PDF-1.4 the report", download.content)

    def test_posting_the_source_file_as_serialized_keeps_the_source_file(self):
        # What a client gets from GET on the source, posted back unchanged.
        serialized = requests.get(
            self.es_file.absolute_url(),
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
        ).json()["file"]

        response = self.post_translation(self.es_file, file=serialized)

        self.assertEqual(201, response.status_code, response.text)
        translation = self.translation_of(self.es_file)
        self.assertEqual(self.es_file.file._p_oid, translation.file._p_oid)
        self.assertEqual(200, self.download(translation).status_code)


class TestTranslationLocator(unittest.TestCase):
    layer = PLONE_RESTAPI_DX_PAM_FUNCTIONAL_TESTING

    def setUp(self):
        if not HAS_MULTILINGUAL:
            return self.skipTest("The plone.app.multilingual is not installed")

        self.portal = self.layer["portal"]
        self.portal_url = self.portal.absolute_url()
        self.request = self.layer["request"]
        alsoProvides(self.layer["request"], IPloneAppMultilingualInstalled)
        login(self.portal, SITE_OWNER_NAME)
        self.es_content = createContentInContainer(
            self.portal["es"], "Document", title="Test document"
        )
        transaction.commit()

    def test_translation_locator(self):
        response = requests.get(
            "{}/@translation-locator?target_language=de".format(
                self.es_content.absolute_url()
            ),
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
        )
        self.assertEqual(200, response.status_code)

        self.assertEqual(self.portal_url + "/de", response.json().get("@id"))


class TestPAMNotinstalled(unittest.TestCase):
    layer = PLONE_RESTAPI_DX_FUNCTIONAL_TESTING

    def setUp(self):
        self.portal = self.layer["portal"]
        self.request = self.layer["request"]
        login(self.portal, SITE_OWNER_NAME)
        self.folder = createContentInContainer(self.portal, "Folder", title="Folder")
        transaction.commit()

    def test_translations(self):
        response = requests.get(
            f"{self.folder.absolute_url()}/@translations",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
        )
        self.assertEqual(404, response.status_code)

    def test_translation_locator(self):
        response = requests.get(
            f"{self.folder.absolute_url()}/@translation-locator",
            headers={"Accept": "application/json"},
            auth=(SITE_OWNER_NAME, SITE_OWNER_PASSWORD),
        )
        self.assertEqual(404, response.status_code)
