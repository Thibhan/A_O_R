
import types

from owlready2 import (
    AllDisjoint,
    DataProperty,
    FunctionalProperty,
    Imp,
    InverseFunctionalProperty,
    IrreflexiveProperty,
    ObjectProperty,
    OwlReadyInconsistentOntologyError,
    SymmetricProperty,
    Thing,
    TransitiveProperty,
    get_ontology,
    sync_reasoner,
)

DATATYPES = {
    "int": int,
    "integer": int,
    "float": float,
    "str": str,
    "string": str,
    "bool": bool,
    "boolean": bool,
}




class Onto:
    """
    Onto_Tbox x Onto_Abox --> Onto
    One ontology: a TBox (schema) and an ABox (facts), same IRI."""

    def __init__(self, iri="http://example.org/onto.owl"):
        """
        iri --> None

        Intialisation off ontologie
        :param iri: adresss off ontologie if the dont exist you can create
        """
        #put method to verif the iri off ontologie
        self.tbox = self.Onto_Tbox(iri)
        self.abox = self.Onto_Abox(self.tbox)

    def save(self, path, format="owl"):
        """
        path x format --> None

        :param path: path off Data_Ressource off ontology

        :param format: format off the Data_Ressource is owl but can change

        """
        self.tbox.save(path, format)

    class Onto_Tbox:
        """
        None --> Onto_Tbox

        Structure off ontology , defintion off classes,properties, ..

        TBox: classes, properties, axioms, SWRL rules, consistency.
        """

        def __init__(self,iri):
            """
            class off inttialation of class onto
            """
            self.iri = iri
            self.onto = get_ontology(iri)
            self.classes = {}
            self.properties = {}
            self.list_rules = []
            self.list_relation = []

        def class_ont(self, name, parent=None):
            """
            Create a class. The parent is Thing when omitted.

            :param name: class name
            :param parent: parent class name, or None
            """
            if name in self.classes:
                print("class already in the ontology")
                return self.classes[name]
            if parent is None:
                base = Thing
            elif parent in self.classes:
                base = self.classes[parent]
            else:
                raise ValueError("parent class " + parent + " does not exist")
            with self.onto:
                self.classes[name] = types.new_class(name, (base,))
            return self.classes[name]

        def assocation_ont(self, name, domain, range, functional=False):
            """
            Create an object property, or a data property when range is a datatype.

            :param name: property name
            :param domain: class where the relation starts
            :param range: class name, or int/float/str/bool
            :param functional: at most one value
            """
            if name in self.properties:
                print("property already in the ontology")
                return self.properties[name]
            if domain not in self.classes:
                raise ValueError("Class " + domain + " does not exist")

            datatype = DATATYPES.get(range) if isinstance(range, str) else None
            if datatype is None and range not in self.classes:
                raise ValueError("Class " + str(range) + " does not exist")

            bases = [DataProperty if datatype is not None else ObjectProperty]
            if functional:
                bases.append(FunctionalProperty)
            with self.onto:
                prop = types.new_class(name, tuple(bases))
                prop.domain = [self.classes[domain]]
                prop.range = [datatype if datatype is not None else self.classes[range]]
            self.properties[name] = prop
            self.list_relation.append((name, domain, range))
            return prop

        def axiome_(self, kind, *args):
            """
            Add a TBox axiom.

            kind:
              disjoint     — class names that cannot overlap
              equivalent   — two class names with the same instances
              subclass     — child, parent (both must already exist)
              some         — class, property, filler  (exists at least one)
              only         — class, property, filler  (all values are of this type)
              min/max/exactly — class, property, cardinality, filler
              inverse      — property, inverse property
              transitive / symmetric / functional / inverse_functional / irreflexive
                           — property name
            """
            kind = kind.lower()
            with self.onto:
                if kind == "disjoint":
                    classes = [self._class(n) for n in args]
                    AllDisjoint(classes)
                elif kind == "equivalent":
                    left, right = args
                    self._class(left).equivalent_to.append(self._class(right))
                elif kind == "subclass":
                    child, parent = args
                    self._class(child).is_a.append(self._class(parent))
                elif kind in ("some", "only"):
                    class_name, prop_name, filler = args
                    prop = self._property(prop_name)
                    restriction = prop.some if kind == "some" else prop.only
                    self._class(class_name).is_a.append(restriction(self._class(filler)))
                elif kind in ("min", "max", "exactly"):
                    class_name, prop_name, card, filler = args
                    prop = self._property(prop_name)
                    builder = getattr(prop, kind)
                    self._class(class_name).is_a.append(builder(int(card), self._class(filler)))
                elif kind == "inverse":
                    left, right = args
                    self._property(left).inverse_property = self._property(right)
                elif kind in (
                    "transitive",
                    "symmetric",
                    "functional",
                    "inverse_functional",
                    "irreflexive",
                ):
                    characteristic = {
                        "transitive": TransitiveProperty,
                        "symmetric": SymmetricProperty,
                        "functional": FunctionalProperty,
                        "inverse_functional": InverseFunctionalProperty,
                        "irreflexive": IrreflexiveProperty,
                    }[kind]
                    self._property(args[0]).is_a.append(characteristic)
                else:
                    raise ValueError("unknown axiom " + kind)

        def rules_ont(self, name, condition, conclusion):
            """
            Compile a SWRL rule into the ontology.

            Each atom is (relation, arg1, arg2):
              ("type", "?x", "Person") or ("hasParent", "?x", "?y")
            conclusion is one atom. Variables start with '?'.
            """
            body = ", ".join(self._atom(atom) for atom in condition)
            head = self._atom(conclusion)
            with self.onto:
                rule = Imp()
                rule.set_as_rule(body + " -> " + head)
                rule.label = [name]
            self.list_rules.append((name, condition, conclusion))
            return rule

        def verfication_by_reasonner(self):
            """
            Run HermiT (owlready2) and report inconsistency.

            HermiT needs a local Java runtime. The method returns a dict
            and does not hide a reasoner failure.
            """
            try:
                with self.onto:
                    sync_reasoner(infer_property_values=True)
            except OwlReadyInconsistentOntologyError as error:
                return {"consistent": False, "error": str(error)}
            except Exception as error:
                return {"consistent": None, "error": str(error)}
            inconsistent = list(self.onto.world.inconsistent_classes())
            return {
                "consistent": len(inconsistent) == 0,
                "inconsistent_classes": [cls.name for cls in inconsistent],
            }

        def save(self, path, format="rdfxml"):
            """Write the ontology. format is rdfxml, ntriples, or turtle."""
            if format == "turtle":
                self.onto.world.as_rdflib_graph().serialize(destination=path, format="turtle")
            else:
                self.onto.save(file=path, format=format)

        def _class(self, name):
            if name not in self.classes:
                raise ValueError("Class " + name + " does not exist")
            return self.classes[name]

        def _property(self, name):
            if name not in self.properties:
                raise ValueError("Property " + name + " does not exist")
            return self.properties[name]

        def _atom(self, atom):
            relation, left, right = atom
            if relation in ("type", "a", "is_a"):
                self._class(right)
                return right + "(" + left + ")"
            self._property(relation)
            return relation + "(" + left + ", " + right + ")"

    class Onto_Abox:
        """ABox: named individuals and relation assertions."""

        def __init__(self, tbox):
            self.tbox = tbox
            self.individuals = {}

        def individual(self, name, class_name):
            """Create an individual of an existing class."""
            if name in self.individuals:
                print("individual already in the ontology")
                return self.individuals[name]
            cls = self.tbox._class(class_name)
            with self.tbox.onto:
                inst = cls(name)
            self.individuals[name] = inst
            return inst

        def fact(self, subject, prop_name, obj):
            """Assert subject --prop--> obj. obj is an individual name or a literal."""
            if subject not in self.individuals:
                raise ValueError("individual " + subject + " does not exist")
            prop = self.tbox._property(prop_name)
            inst = self.individuals[subject]
            if prop_name in self.tbox.properties and self._is_data(prop):
                value = obj
            else:
                if obj not in self.individuals:
                    raise ValueError("individual " + str(obj) + " does not exist")
                value = self.individuals[obj]
            with self.tbox.onto:
                current = getattr(inst, prop_name)
                if value not in current:
                    current.append(value)

        def _is_data(self, prop):
            return DataProperty in prop.mro()
