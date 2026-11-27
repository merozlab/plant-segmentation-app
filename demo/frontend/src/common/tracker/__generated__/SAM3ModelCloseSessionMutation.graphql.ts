/**
 * @generated SignedSource<<960565640fa36c431fdefd4e47eef260>>
 * @lightSyntaxTransform
 * @nogrep
 */

/* tslint:disable */
/* eslint-disable */
// @ts-nocheck

import { ConcreteRequest, Mutation } from 'relay-runtime';
export type CloseSessionInput = {
  sessionId: string;
};
export type SAM3ModelCloseSessionMutation$variables = {
  input: CloseSessionInput;
};
export type SAM3ModelCloseSessionMutation$data = {
  readonly closeSession: {
    readonly success: boolean;
  };
};
export type SAM3ModelCloseSessionMutation = {
  response: SAM3ModelCloseSessionMutation$data;
  variables: SAM3ModelCloseSessionMutation$variables;
};

const node: ConcreteRequest = (function(){
var v0 = [
  {
    "defaultValue": null,
    "kind": "LocalArgument",
    "name": "input"
  }
],
v1 = [
  {
    "alias": null,
    "args": [
      {
        "kind": "Variable",
        "name": "input",
        "variableName": "input"
      }
    ],
    "concreteType": "CloseSession",
    "kind": "LinkedField",
    "name": "closeSession",
    "plural": false,
    "selections": [
      {
        "alias": null,
        "args": null,
        "kind": "ScalarField",
        "name": "success",
        "storageKey": null
      }
    ],
    "storageKey": null
  }
];
return {
  "fragment": {
    "argumentDefinitions": (v0/*: any*/),
    "kind": "Fragment",
    "metadata": null,
    "name": "SAM3ModelCloseSessionMutation",
    "selections": (v1/*: any*/),
    "type": "Mutation",
    "abstractKey": null
  },
  "kind": "Request",
  "operation": {
    "argumentDefinitions": (v0/*: any*/),
    "kind": "Operation",
    "name": "SAM3ModelCloseSessionMutation",
    "selections": (v1/*: any*/)
  },
  "params": {
    "cacheID": "d3289f114cd2eb6ea6407a6baa21377c",
    "id": null,
    "metadata": {},
    "name": "SAM3ModelCloseSessionMutation",
    "operationKind": "mutation",
    "text": "mutation SAM3ModelCloseSessionMutation(\n  $input: CloseSessionInput!\n) {\n  closeSession(input: $input) {\n    success\n  }\n}\n"
  }
};
})();

(node as any).hash = "64b0a44bfdb19ef646a778405f6bd043";

export default node;
