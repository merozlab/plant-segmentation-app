/**
 * @generated SignedSource<<4916521f3a906d291b958c14bb38a10e>>
 * @lightSyntaxTransform
 * @nogrep
 */

/* tslint:disable */
/* eslint-disable */
// @ts-nocheck

import { ConcreteRequest, Mutation } from 'relay-runtime';
export type StartSessionInput = {
  path: string;
};
export type SAM3ModelStartSessionMutation$variables = {
  input: StartSessionInput;
};
export type SAM3ModelStartSessionMutation$data = {
  readonly startSession: {
    readonly sessionId: string;
  };
};
export type SAM3ModelStartSessionMutation = {
  response: SAM3ModelStartSessionMutation$data;
  variables: SAM3ModelStartSessionMutation$variables;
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
    "concreteType": "StartSession",
    "kind": "LinkedField",
    "name": "startSession",
    "plural": false,
    "selections": [
      {
        "alias": null,
        "args": null,
        "kind": "ScalarField",
        "name": "sessionId",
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
    "name": "SAM3ModelStartSessionMutation",
    "selections": (v1/*: any*/),
    "type": "Mutation",
    "abstractKey": null
  },
  "kind": "Request",
  "operation": {
    "argumentDefinitions": (v0/*: any*/),
    "kind": "Operation",
    "name": "SAM3ModelStartSessionMutation",
    "selections": (v1/*: any*/)
  },
  "params": {
    "cacheID": "cce0888769114c3deeac86de8ece05b5",
    "id": null,
    "metadata": {},
    "name": "SAM3ModelStartSessionMutation",
    "operationKind": "mutation",
    "text": "mutation SAM3ModelStartSessionMutation(\n  $input: StartSessionInput!\n) {\n  startSession(input: $input) {\n    sessionId\n  }\n}\n"
  }
};
})();

(node as any).hash = "3a4626af2ac77d05dedbf06ec546facc";

export default node;
