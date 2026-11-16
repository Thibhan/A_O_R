# first  extract information of document
# constract the ontology automaticaly
class Extract_document:
    """
    class extract information fromm any document :
    """
class Onto :

    class Onto_Tbox:
      """
      Creation Tbox for structure off the ontology
      """
      def __init__(self):
         self.root = ""
         self.size = 0
         self.list_class = []
         self.list_relation = []
         self.list_rules = []
         self.list_properties = []
         self.list_axiome= []


      def class_root(self, name="Thing"):
         """
         Create the root class of the ontology
         add +1 to size and the root to list
         :return:
         """
         self.root = name
         self.list_class.append(name)
         self.size += 1

      def class_ont(self, name, parent=None):
         """
         Create classe nessary for the ontology.
         :param name: name of the new class
         :param parent: parent class (the root if None)
         :return:
         """
         if name in self.list_class:
            print("class in awlerady in the ontology")
            return
         parent = parent or self.root
         if parent not in self.list_class:
            raise ValueError("Parent class "+parent+" does not exist")
         self.list_class.append(name)
         self.list_relation.append((name, "is_a", parent))
         self.size += 1

      def axiome_(self):
         """

         :return:
         """
      def rules_ont(self, name, condition, conclusion):
         """
         create rules
         :param name: name of the rule
         :param condition: list of (relation, domain, range) that must be true
         :param conclusion: (relation, domain, range) that follows
         :return:
         """
         self.list_rules.append((name, condition, conclusion))

      def assocation_ont(self, name, domain, range):
         """
         Create realiton for ontology
         :param name: name of the relation
         :param domain: class where the relation starts
         :param range_: class where the relation ends
         :return:
         """
         for c in (domain, range):
             if c not in self.list_class:
                 raise ValueError("Class "+c+" does not exist")
         self.list_relation.append((name, domain, range))

      def verfication_by_reasonner(self):
        """
        Check  the ontology by reasonner
        :return:
        """


    class Onto_Abox:
        """"""