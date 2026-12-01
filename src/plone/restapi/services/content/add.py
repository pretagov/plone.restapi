from AccessControl import getSecurityManager
from Acquisition import aq_base
from Acquisition.interfaces import IAcquirer
from plone.dexterity.utils import iterSchemata
from plone.restapi import HAS_MULTILINGUAL
from plone.restapi.bbb import ILanguage
from plone.restapi.bbb import safe_hasattr
from plone.restapi.deserializer import json_body
from plone.restapi.exceptions import DeserializationError
from plone.restapi.interfaces import IDeserializeFromJson
from plone.restapi.interfaces import ISerializeToJson
from plone.restapi.services import Service
from plone.restapi.services.content.utils import add
from plone.restapi.services.content.utils import create
from Products.CMFCore.permissions import ManagePortal
from Products.CMFCore.utils import getToolByName
from zExceptions import BadRequest
from zExceptions import Unauthorized
from zope.component import getMultiAdapter
from zope.component import queryAdapter
from zope.component import queryMultiAdapter
from zope.event import notify
from zope.interface import alsoProvides
from zope.lifecycleevent import ObjectCreatedEvent
from zope.schema import getFields

import plone.protect.interfaces

if HAS_MULTILINGUAL:
    from plone.app.multilingual.dx.interfaces import ILanguageIndependentField
    from plone.app.multilingual.interfaces import ILanguageIndependentFieldsManager
    from plone.app.multilingual.interfaces import IPloneAppMultilingualInstalled
    from plone.app.multilingual.interfaces import ITranslationManager


class FolderPost(Service):
    """Creates a new content object."""

    def reply(self):
        data = json_body(self.request)

        type_ = data.get("@type", None)
        id_ = data.get("id", None)
        title = data.get("title", None)
        translation_of = data.get("translation_of", None)
        language = data.get("language", None)
        uid = data.get("UID", None)

        if not type_:
            raise BadRequest("Property '@type' is required")

        # Disable CSRF protection
        if "IDisableCSRFProtection" in dir(plone.protect.interfaces):
            alsoProvides(self.request, plone.protect.interfaces.IDisableCSRFProtection)

        sm = getSecurityManager()
        # ManagePortal is required to set the uid of an object during creation
        if uid and not sm.checkPermission(ManagePortal, self.context):
            self.request.response.setStatus(403)
            msg = "Setting UID of an object requires Manage Portal permission"
            return dict(error=dict(type="Forbidden", message=msg))

        translation_source = None
        if (
            HAS_MULTILINGUAL
            and IPloneAppMultilingualInstalled.providedBy(self.request)
            and translation_of
            and language
        ):
            translation_source = self.get_object(translation_of)

        try:
            obj = create(self.context, type_, id_=id_, title=title)
        except Unauthorized as exc:
            self.request.response.setStatus(403)
            return dict(error=dict(type="Forbidden", message=str(exc)))
        except BadRequest as exc:
            self.request.response.setStatus(400)
            return dict(error=dict(type="Bad Request", message=str(exc)))

        # Acquisition wrap temporarily to satisfy things like vocabularies
        # depending on tools
        temporarily_wrapped = False
        if IAcquirer.providedBy(obj) and not safe_hasattr(obj, "aq_base"):
            obj = obj.__of__(self.context)
            temporarily_wrapped = True

        # Update fields
        deserializer = queryMultiAdapter((obj, self.request), IDeserializeFromJson)
        if deserializer is None:
            self.request.response.setStatus(501)
            return dict(
                error=dict(message=f"Cannot deserialize type {obj.portal_type}")
            )

        deserializer_kwargs = {}
        if translation_source is not None:
            deserializer_kwargs["data"] = self.copy_language_independent_fields(
                translation_source, obj, language, data
            )

        try:
            deserializer(validate_all=True, create=True, **deserializer_kwargs)
        except DeserializationError as e:
            self.request.response.setStatus(400)
            return dict(error=dict(type="DeserializationError", message=str(e)))

        if temporarily_wrapped:
            obj = aq_base(obj)

        if uid:
            setattr(obj, "_plone.uuid", uid)

        if not getattr(deserializer, "notifies_create", False):
            notify(ObjectCreatedEvent(obj))

        obj = add(self.context, obj, rename=not bool(id_))

        # Link translation given the translation_of property
        if translation_source:
            manager = ITranslationManager(translation_source)
            manager.register_translation(language, obj)

        self.request.response.setStatus(201)
        self.request.response.setHeader("Location", obj.absolute_url())

        serializer = queryMultiAdapter((obj, self.request), ISerializeToJson)

        serialized_obj = serializer()

        # HypermediaBatch can't determine the correct canonical URL for
        # objects that have just been created via POST - so we make sure
        # to set it here
        serialized_obj["@id"] = obj.absolute_url()

        return serialized_obj

    def copy_language_independent_fields(self, source, obj, language, data):
        """Give a new translation its source's language-independent fields, as
        plone.app.multilingual's own translation add form does, and return the
        request data without them, so the source's values always win.

        They are copied before the data is deserialized, so a required one the
        request leaves out still validates.
        """
        manager = queryAdapter(source, ILanguageIndependentFieldsManager)
        if manager is None or not manager.has_independent_fields():
            return data

        # copy_fields reads the translation's language (to point relations at
        # their translations), and the new object has none yet.
        ILanguage(obj).set_language(language)
        manager.copy_fields(obj)

        independent = {
            name
            for schema in iterSchemata(obj)
            for name, field in getFields(schema).items()
            if ILanguageIndependentField.providedBy(field)
        }
        return {key: value for key, value in data.items() if key not in independent}

    def get_object(self, key):
        portal = getMultiAdapter(
            (self.context, self.request), name="plone_portal_state"
        ).portal()
        catalog = getToolByName(self.context, "portal_catalog")

        if key.startswith(portal.absolute_url()):
            # Resolve by URL
            key = key[len(portal.absolute_url()) + 1 :]
            return portal.restrictedTraverse(key, None)
        elif key.startswith("/"):
            # Resolve by path
            return portal.restrictedTraverse(key.lstrip("/"), None)
        else:
            # Resolve by UID
            brain = catalog(UID=key)
            if brain:
                return brain[0].getObject()
