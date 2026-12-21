API reference
=============

.. currentmodule:: saxargparse

Declarative parsing
-------------------

.. autoclass:: SAXParser
   :members:

Decorators
~~~~~~~~~~

.. autofunction:: argument

.. autofunction:: arg_group

.. autofunction:: mutex_group

.. autofunction:: help

.. autofunction:: version

Groups
~~~~~~

.. autoclass:: ArgGroup
   :members:

.. autoclass:: MutexGroup
   :members:

Programmatic parsing
--------------------

.. autoclass:: Parser
   :members:

.. autoclass:: SubParsersAction
   :members:

.. autoclass:: ArgumentParser
   :members:

Events
------

.. autoclass:: Event

Lifecycle
~~~~~~~~~

.. autoclass:: StartEvent
   :members:

.. autoclass:: EndEvent
   :members:

Values
~~~~~~

.. autoclass:: OptionEvent
   :members:

.. autoclass:: PositionalEvent
   :members:

.. autoclass:: DefaultEvent
   :members:

Help and version requests
~~~~~~~~~~~~~~~~~~~~~~~~~

.. autoclass:: HelpRequestedEvent
   :members:

.. autoclass:: VersionRequestedEvent
   :members:

Subparsers
~~~~~~~~~~

.. autoclass:: SubparserStartEvent
   :members:

.. autoclass:: SubparserEndEvent
   :members:

Notifications
~~~~~~~~~~~~~

.. autoclass:: WarningEvent
   :members:

.. autoclass:: UnknownOptionEvent
   :members:

.. autoclass:: UnknownPositionalEvent
   :members:

Errors
~~~~~~

.. autoclass:: ErrorEvent
   :members:

.. autoclass:: AmbiguousOptionEvent
   :members:

.. autoclass:: WrongArgCountEvent
   :members:

.. autoclass:: InvalidValueEvent
   :members:

.. autoclass:: DuplicateEvent
   :members:

.. autoclass:: NoMatchEvent
   :members:

.. autoclass:: AtFileErrorEvent
   :members:

.. autoclass:: SubparserUnknownEvent
   :members:

.. autoclass:: RequiredMissingEvent
   :members:

.. autoclass:: MutexViolationEvent
   :members:

.. autoclass:: MutexRequiredEvent
   :members:

Help formatting
---------------

Pass one of these as ``SAXParser.FORMATTER``, ``Parser(formatter_class=...)``
or ``ArgumentParser(formatter_class=...)``. As in :mod:`argparse`, only the
class names are public API; the formatters' methods are implementation
details.

.. autoclass:: HelpFormatter

.. autoclass:: RawDescriptionHelpFormatter

.. autoclass:: RawTextHelpFormatter

.. autoclass:: ArgumentDefaultsHelpFormatter

.. autoclass:: MetavarTypeHelpFormatter

Actions and constants
---------------------

Actions
~~~~~~~

.. autoclass:: Action
   :members:

.. autoclass:: HelpAction
   :members:

.. autoclass:: VersionAction
   :members:

.. autofunction:: make_action

Constants
~~~~~~~~~

.. autodata:: SUPPRESS

.. autodata:: OPTIONAL

.. autodata:: ZERO_OR_MORE

.. autodata:: ONE_OR_MORE

.. autodata:: PARSER

.. autodata:: REMAINDER

Exceptions and namespace
------------------------

.. autoclass:: ArgumentError
   :members:

.. autoclass:: ArgumentTypeError
   :members:

.. autoclass:: Namespace
   :members:
